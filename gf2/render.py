"""FFmpeg renderer: Ken Burns clips, xfade joins, burned-in subtitles, loudness.

Transition semantics: Scene.transition is the transition INTO that scene.
Visuals inside one scene are joined with a short crossfade.
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

from .deps import require_tools
from .models import Camera, DocumentaryPlan, Transition, VisualKind
from .store import ProjectStore
from .subtitles import build_cues, write_ass, write_srt


class RenderError(RuntimeError):
    """Rendering failed or the output did not pass verification."""


@dataclass(frozen=True)
class RenderSettings:
    width: int = 1920
    height: int = 1080
    fps: int = 30
    crf: int = 18
    preset: str = "medium"
    zoom: float = 0.12
    supersample: int = 2


XFADE = {
    Transition.CROSSFADE: ("fade", 0.5),
    Transition.FADE_BLACK: ("fadeblack", 0.8),
    Transition.WIPE: ("wipeleft", 0.6),
}
WITHIN_SCENE = ("fade", 0.4)
DURATION_TOLERANCE_S = 0.3
TIMEOUT_S = 3600


def _run(cmd: list[str], what: str, cwd: Path | None = None) -> None:
    proc = subprocess.run(
        cmd, capture_output=True, text=True, timeout=TIMEOUT_S, cwd=cwd
    )
    if proc.returncode != 0:
        raise RenderError(f"{what} failed: {proc.stderr.strip()[-300:]}")


def probe(path: Path) -> dict:
    proc = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries",
         "format=duration:stream=codec_type,codec_name,width,height,"
         "r_frame_rate,sample_rate,channels",
         "-of", "json", str(path)],
        capture_output=True, text=True, timeout=120,
    )
    if proc.returncode != 0:
        raise RenderError(f"ffprobe failed on {path.name}: {proc.stderr.strip()[-200:]}")
    return json.loads(proc.stdout)


def _kenburns(camera: Camera, frames: int, s: RenderSettings) -> str:
    zmax = 1 + s.zoom
    x = "x='iw/2-(iw/zoom/2)'"
    y = "y='ih/2-(ih/zoom/2)'"
    if camera is Camera.ZOOM_IN:
        z = f"z='1+{s.zoom}*on/{frames}'"
    elif camera is Camera.ZOOM_OUT:
        z = f"z='{zmax:.4f}-{s.zoom}*on/{frames}'"
    elif camera is Camera.PAN_LEFT:
        z = f"z='{zmax:.4f}'"
        x = f"x='(iw-iw/zoom)*(1-on/{frames})'"
    elif camera is Camera.PAN_RIGHT:
        z = f"z='{zmax:.4f}'"
        x = f"x='(iw-iw/zoom)*on/{frames}'"
    else:
        z = "z='1'"
    return f"zoompan={z}:{x}:{y}:d={frames}:s={s.width}x{s.height}:fps={s.fps}"


def _load_assets(store: ProjectStore, plan: DocumentaryPlan) -> dict[str, Path]:
    if not store.exists("assets.json"):
        raise RenderError("assets.json missing: no ref -> file mapping")
    mapping = store.read_json("assets.json")
    found: dict[str, Path] = {}
    missing: list[str] = []
    for sc in plan.scenes:
        for v in sc.visuals:
            rel = mapping.get(v.ref)
            if not rel:
                missing.append(v.ref)
                continue
            p = Path(rel)
            if not p.is_absolute():
                p = store.root / p
            if not p.is_file() or p.stat().st_size == 0:
                missing.append(v.ref)
                continue
            found[v.ref] = p.resolve()
    if missing:
        raise RenderError("missing assets for: " + ", ".join(sorted(set(missing))))
    return found


@dataclass
class _Row:
    scene_id: str
    transition: Transition
    visual_index: int
    ref: str
    camera: Camera
    frames: int
    end: int
    tail: int = 0
    xfade: str = "fade"


def _rows(plan: DocumentaryPlan, s: RenderSettings) -> list[_Row]:
    rows: list[_Row] = []
    cum = 0.0
    prev_end = 0
    for sc in plan.scenes:
        for k, v in enumerate(sc.visuals):
            cum += v.seconds
            end = round(cum * s.fps)
            rows.append(_Row(sc.id, sc.transition, k, v.ref, v.camera, end - prev_end, end))
            prev_end = end
    for i in range(len(rows) - 1):
        cur, nxt = rows[i], rows[i + 1]
        if nxt.scene_id == cur.scene_id:
            name, dur = WITHIN_SCENE
        elif nxt.transition is Transition.CUT:
            name, dur = "fade", 1.0 / s.fps
        else:
            name, dur = XFADE[nxt.transition]
        cur.xfade = name
        cur.tail = max(1, round(dur * s.fps))
    for i, r in enumerate(rows):
        head = rows[i - 1].tail if i else 0
        if r.frames < head + r.tail + 1:
            raise RenderError(
                f"scene {r.scene_id} visual {r.visual_index}: {r.frames} frames "
                f"too short for transitions ({head}+{r.tail})"
            )
    return rows


def _clip(store: ProjectStore, row: _Row, image: Path, s: RenderSettings) -> tuple[Path, bool]:
    frames = row.frames + row.tail
    st = image.stat()
    key = hashlib.sha1(
        f"v1|{image}|{st.st_size}|{st.st_mtime_ns}|{row.camera.value}|{frames}|"
        f"{s.width}x{s.height}|{s.fps}|{s.crf}|{s.preset}|{s.zoom}|{s.supersample}"
        .encode()
    ).hexdigest()[:16]
    out = store.path("clips", f"{key}.mp4")
    if out.is_file() and out.stat().st_size > 0:
        return out, True
    ssw, ssh = s.width * s.supersample, s.height * s.supersample
    vf = (
        f"scale={ssw}:{ssh}:force_original_aspect_ratio=increase,"
        f"crop={ssw}:{ssh},{_kenburns(row.camera, frames, s)},"
        "setsar=1,format=yuv420p"
    )
    part = out.with_name(out.stem + ".part.mp4")
    _run(
        ["ffmpeg", "-y", "-v", "error", "-i", str(image), "-vf", vf,
         "-frames:v", str(frames), "-an", "-c:v", "libx264",
         "-preset", s.preset, "-crf", str(max(10, s.crf - 4)),
         "-pix_fmt", "yuv420p", str(part)],
        f"clip {row.scene_id}/{row.visual_index}",
    )
    os.replace(part, out)
    return out, False


def render_documentary(
    store: ProjectStore,
    plan: DocumentaryPlan,
    settings: RenderSettings = RenderSettings(),
    output: str = "final.mp4",
) -> Path:
    require_tools("ffmpeg", "ffprobe")
    s = settings
    if s.width % 2 or s.height % 2:
        raise RenderError("width and height must be even")
    plan.ensure_valid()
    for sc in plan.scenes:
        for v in sc.visuals:
            if v.kind is VisualKind.VIDEO:
                raise RenderError(f"video visuals not supported yet: {v.ref}")
    narration = store.root / "narration.wav"
    if not narration.is_file():
        raise RenderError("narration.wav missing: run narration first")
    if not store.exists("timing.json"):
        raise RenderError("timing.json missing: run narration first")
    audio_s = store.read_json("timing.json")["scene_audio_s"]
    assets = _load_assets(store, plan)
    rows = _rows(plan, s)

    clips: list[Path] = []
    reused = 0
    for row in rows:
        path, was_cached = _clip(store, row, assets[row.ref], s)
        clips.append(path)
        reused += int(was_cached)

    total_frames = rows[-1].end
    total_s = total_frames / s.fps
    if total_s < 2.0:
        raise RenderError(f"video too short ({total_s:.2f}s)")

    cues = build_cues(plan, audio_s)
    write_ass(store.path("subs.ass"), cues, s.width, s.height)
    write_srt(store.path("subs.srt"), cues)

    lines = [
        f"[{i}:v]fps={s.fps},settb=1/{s.fps},setpts=PTS-STARTPTS,format=yuv420p[v{i}]"
        for i in range(len(clips))
    ]
    prev = "v0"
    for i in range(len(rows) - 1):
        d = rows[i].tail / s.fps
        off = rows[i].end / s.fps
        lines.append(
            f"[{prev}][v{i + 1}]xfade=transition={rows[i].xfade}:"
            f"duration={d:.4f}:offset={off:.4f}[x{i + 1}]"
        )
        prev = f"x{i + 1}"
    lines.append(
        f"[{prev}]ass=subs.ass,fade=t=in:st=0:d=0.5,"
        f"fade=t=out:st={total_s - 1:.3f}:d=1[vout]"
    )
    script = store.path("filter.txt")
    script.write_text(";\n".join(lines), encoding="utf-8")

    cmd = ["ffmpeg", "-y", "-v", "error"]
    for c in clips:
        cmd += ["-i", str(c.resolve())]
    cmd += ["-i", str(narration.resolve()), "-filter_complex_script", "filter.txt",
            "-map", "[vout]", "-map", f"{len(clips)}:a",
            "-c:v", "libx264", "-preset", s.preset, "-crf", str(s.crf),
            "-pix_fmt", "yuv420p",
            "-af", "loudnorm=I=-16:TP=-1.5:LRA=11,aresample=48000,"
                   f"afade=t=out:st={total_s - 1:.3f}:d=1",
            "-c:a", "aac", "-b:a", "192k", "-ac", "2", "-ar", "48000",
            "-movflags", "+faststart", "final.part.mp4"]
    root = store.root.resolve()
    _run(cmd, "final render", cwd=root)

    part = root / "final.part.mp4"
    info = probe(part)
    vids = [x for x in info["streams"] if x["codec_type"] == "video"]
    auds = [x for x in info["streams"] if x["codec_type"] == "audio"]
    if not vids or not auds:
        raise RenderError("output lacks a video or audio stream")
    if (vids[0]["width"], vids[0]["height"]) != (s.width, s.height):
        raise RenderError(f"output size {vids[0]['width']}x{vids[0]['height']} wrong")
    if Fraction(vids[0]["r_frame_rate"]) != s.fps:
        raise RenderError(f"output fps {vids[0]["r_frame_rate"]} != {s.fps}")
    dur = float(info["format"]["duration"])
    if abs(dur - total_s) > DURATION_TOLERANCE_S:
        raise RenderError(f"output {dur:.2f}s differs from plan {total_s:.2f}s")

    final = root / output
    os.replace(part, final)

    credits: dict[str, str] = {}
    for sc in plan.scenes:
        for v in sc.visuals:
            if v.credit.strip():
                credits.setdefault(v.ref, v.credit)
    store.write_json("credits.json", credits)
    store.write_json(
        "render_report.json",
        {
            "output": output,
            "width": s.width,
            "height": s.height,
            "fps": s.fps,
            "duration_s": dur,
            "planned_s": total_s,
            "clips_total": len(clips),
            "clips_reused": reused,
            "cues": len(cues),
            "audio_codec": auds[0]["codec_name"],
            "audio_rate": auds[0]["sample_rate"],
        },
    )
    return final
