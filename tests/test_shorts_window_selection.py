"""Test for create_shorts_plan window selection optimality.

Verifies that the chosen contiguous window has the maximum score
among all valid windows (brute force comparison).
"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from geofactory.media.shorts_generator import create_shorts_plan


SAMPLE_MANIFEST = {
    'scenes': [
        {'scene_id': 'sc-001', 'start_s': 0.0, 'end_s': 15.0, 'visual_objective': 'cold_open'},
        {'scene_id': 'sc-002', 'start_s': 15.0, 'end_s': 35.0, 'visual_objective': 'engineering_demo'},
        {'scene_id': 'sc-003', 'start_s': 35.0, 'end_s': 55.0, 'visual_objective': 'archival_footage'},
        {'scene_id': 'sc-004', 'start_s': 55.0, 'end_s': 75.0, 'visual_objective': 'comparison_montage'},
        {'scene_id': 'sc-005', 'start_s': 75.0, 'end_s': 90.0, 'visual_objective': 'closing_beat'},
    ]
}

SAMPLE_ALLOCATIONS = {
    'allocations': {
        'sc-001': [{'licence': 'Public domain'}],
        'sc-002': [{'licence': 'CC BY 4.0'}],
        'sc-003': [],
        'sc-004': [{'licence': 'CC BY-SA 4.0'}],
        'sc-005': [{'licence': 'CC BY 4.0'}],
    }
}


def calculate_scene_score(scene, allocations):
    """Calculate score for a single scene (mirrors create_shorts_plan logic)."""
    score = 0
    obj = scene.get('visual_objective', '')
    if obj in ('cold_open', 'map_zoom', 'map_context'):
        score += 30
    elif obj in ('engineering_demo', 'comparison_montage', 'data_chart'):
        score += 25
    elif obj in ('archival_footage', 'cinematic_footage', 'satellite_imagery'):
        score += 20
    elif obj == 'closing_beat':
        score += 30
    elif obj == 'title_card':
        score += 15
    else:
        score += 10
    
    scene_id = scene['scene_id']
    if allocations.get(scene_id):
        score += 15
    
    duration = scene['end_s'] - scene['start_s']
    if duration <= 15:
        score += 10
    elif duration <= 25:
        score += 5
    
    return score


def brute_force_best_window(scenes, allocations, target_duration, max_scene_dur=8.0):
    """Find the best contiguous window by brute force."""
    best_window = None
    best_score = -1
    best_start = -1
    
    for start_idx in range(len(scenes)):
        total_dur = 0.0
        window = []
        window_score = 0
        
        for scene in scenes[start_idx:]:
            scene_dur = scene['end_s'] - scene['start_s']
            capped_dur = min(scene_dur, max_scene_dur)
            
            if total_dur + capped_dur <= target_duration:
                window.append(scene)
                total_dur += capped_dur
                window_score += calculate_scene_score(scene, allocations)
            else:
                break
            
            if total_dur >= target_duration * 0.7:
                break
        
        if window and window_score > best_score:
            best_score = window_score
            best_window = window
            best_start = start_idx
    
    return best_window, best_score, best_start


class TestShortsWindowSelection(unittest.TestCase):
    """Test that create_shorts_plan selects optimal window."""

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.package_dir = Path(self.temp_dir)
        
        (self.package_dir / 'scene_manifest.json').write_text(
            json.dumps(SAMPLE_MANIFEST), encoding='utf-8'
        )
        (self.package_dir / 'asset_allocations.json').write_text(
            json.dumps(SAMPLE_ALLOCATIONS), encoding='utf-8'
        )
        (self.package_dir / 'narration.wav').write_bytes(b'RIFF\x24\x00\x00\x00WAVEfmt ')
        (self.package_dir / 'subtitles.srt').write_text(
            '1\n00:00:00,000 --> 00:00:05,000\nTest\n', encoding='utf-8'
        )

    def tearDown(self):
        import shutil
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_independent_oracle_covers_random_contiguous_windows(self):
        """Compare production selection with a separate exhaustive scorer."""
        import random
        rng = random.Random(1234)
        for case in range(25):
            scenes = []
            for i in range(rng.randint(3, 8)):
                start = i * rng.randint(8, 20)
                duration = rng.randint(5, 20)
                scenes.append({
                    "scene_id": f"sc-{i}",
                    "start_s": float(start),
                    "end_s": float(start + duration),
                    "visual_objective": rng.choice([
                        "cold_open", "engineering_demo", "archival_footage",
                        "comparison_montage", "closing_beat", "other",
                    ]),
                })
            manifest = {"scenes": scenes}
            allocations = {"allocations": {
                s["scene_id"]: ([{"licence": "CC0"}] if rng.choice([True, False]) else [])
                for s in scenes
            }}
            for target in (30.0, 45.0, 60.0):
                plan = create_shorts_plan(
                    manifest=manifest,
                    allocations=allocations,
                    db_records=[],
                    package_dir=self.package_dir,
                    target_duration=target,
                )
                best, _score, _start = brute_force_best_window(
                    scenes, allocations["allocations"], target
                )
                selected_ids = [s["scene_id"] for s in plan.scenes]
                if best:
                    independent_ids = [s["scene_id"] for s in best]
                    # Independent score ties may select a different but equally good
                    # contiguous window. Compare independent vs selected scores.
                    selected_score = sum(
                        calculate_scene_score(s, allocations["allocations"])
                        for s in plan.scenes
                    )
                    independent_score = sum(
                        calculate_scene_score(s, allocations["allocations"])
                        for s in best
                    )
                    self.assertEqual(selected_score, independent_score)

    def test_window_optimality_30s(self):
        """Test that 30s target picks optimal window."""
        plan = create_shorts_plan(
            manifest=SAMPLE_MANIFEST,
            allocations=SAMPLE_ALLOCATIONS,
            db_records=[],
            package_dir=self.package_dir,
            target_duration=30.0,
        )
        
        # Brute force check
        best_window, best_score, best_start = brute_force_best_window(
            SAMPLE_MANIFEST['scenes'], SAMPLE_ALLOCATIONS['allocations'], 30.0
        )
        
        selected_ids = [s['scene_id'] for s in plan.scenes]
        optimal_ids = [s['scene_id'] for s in best_window]
        
        print(f'Target 30s: selected={selected_ids}, optimal={optimal_ids}')
        print(f'Selected score: {sum(calculate_scene_score(s, SAMPLE_ALLOCATIONS["allocations"]) for s in plan.scenes)}')
        print(f'Optimal score: {best_score}')
        
        # The selected window should have the same score as the optimal
        selected_score = sum(calculate_scene_score(s, SAMPLE_ALLOCATIONS['allocations']) for s in plan.scenes)
        self.assertEqual(selected_score, best_score, 
            f'Selected window score {selected_score} != optimal {best_score}')

    def test_window_optimality_45s(self):
        """Test that 45s target picks optimal window."""
        plan = create_shorts_plan(
            manifest=SAMPLE_MANIFEST,
            allocations=SAMPLE_ALLOCATIONS,
            db_records=[],
            package_dir=self.package_dir,
            target_duration=45.0,
        )
        
        best_window, best_score, best_start = brute_force_best_window(
            SAMPLE_MANIFEST['scenes'], SAMPLE_ALLOCATIONS['allocations'], 45.0
        )
        
        selected_ids = [s['scene_id'] for s in plan.scenes]
        optimal_ids = [s['scene_id'] for s in best_window]
        
        print(f'Target 45s: selected={selected_ids}, optimal={optimal_ids}')
        
        selected_score = sum(calculate_scene_score(s, SAMPLE_ALLOCATIONS['allocations']) for s in plan.scenes)
        self.assertEqual(selected_score, best_score,
            f'Selected window score {selected_score} != optimal {best_score}')

    def test_window_optimality_60s(self):
        """Test that 60s target picks optimal window."""
        plan = create_shorts_plan(
            manifest=SAMPLE_MANIFEST,
            allocations=SAMPLE_ALLOCATIONS,
            db_records=[],
            package_dir=self.package_dir,
            target_duration=60.0,
        )
        
        best_window, best_score, best_start = brute_force_best_window(
            SAMPLE_MANIFEST['scenes'], SAMPLE_ALLOCATIONS['allocations'], 60.0
        )
        
        selected_ids = [s['scene_id'] for s in plan.scenes]
        optimal_ids = [s['scene_id'] for s in best_window]
        
        print(f'Target 60s: selected={selected_ids}, optimal={optimal_ids}')
        
        selected_score = sum(calculate_scene_score(s, SAMPLE_ALLOCATIONS['allocations']) for s in plan.scenes)
        self.assertEqual(selected_score, best_score,
            f'Selected window score {selected_score} != optimal {best_score}')

    def test_closing_beat_inclusion(self):
        """Test that closing_beat (high score) is considered.
        
        Note: Current algorithm picks best contiguous window by score.
        closing_beat (sc-005) has score 55 (same as cold_open) but is at the end.
        It will only be included if target_duration is long enough to reach it.
        """
        # At 60s, closing_beat should be included
        plan = create_shorts_plan(
            manifest=SAMPLE_MANIFEST,
            allocations=SAMPLE_ALLOCATIONS,
            db_records=[],
            package_dir=self.package_dir,
            target_duration=60.0,
        )
        
        scene_ids = [s['scene_id'] for s in plan.scenes]
        print(f'60s window: {scene_ids}')
        
        # At 60s with 8s cap per scene, we can fit 5 scenes (40s total)
        # The optimal window includes all 5 scenes
        self.assertIn('sc-005', scene_ids, 'closing_beat should be included at 60s')
        
        # At 45s, the independent oracle does not include closing_beat.
        plan = create_shorts_plan(
            manifest=SAMPLE_MANIFEST,
            allocations=SAMPLE_ALLOCATIONS,
            db_records=[],
            package_dir=self.package_dir,
            target_duration=45.0,
        )
        
        scene_ids = [s['scene_id'] for s in plan.scenes]
        print(f'45s window: {scene_ids}')
        
        # This is the current behavior - window starting at sc-001 has score 170
        # Window starting at sc-003 (including closing_beat) has score 125
        # So sc-001 window is correctly picked
        self.assertNotIn('sc-005', scene_ids, 'closing_beat not included at 45s (by design)')

    def test_chronological_order_preserved(self):
        """Verify scenes in plan are in chronological order."""
        for target in [30.0, 45.0, 60.0]:
            plan = create_shorts_plan(
                manifest=SAMPLE_MANIFEST,
                allocations=SAMPLE_ALLOCATIONS,
                db_records=[],
                package_dir=self.package_dir,
                target_duration=target,
            )
            
            # Check chronological order (by original start_s)
            starts = [s['start_s'] for s in plan.scenes]
            self.assertEqual(starts, sorted(starts), f'Scenes not in chronological order at {target}s')
            
            # Check shorts_start is sequential
            shorts_starts = [s['shorts_start'] for s in plan.scenes]
            for i in range(len(shorts_starts) - 1):
                self.assertAlmostEqual(shorts_starts[i+1] - shorts_starts[i], 
                    plan.scenes[i]['shorts_duration'], places=1)


if __name__ == '__main__':
    unittest.main()
