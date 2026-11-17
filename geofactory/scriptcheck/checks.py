"""Deterministic script quality checks for documentary narration."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any


@dataclass
class CheckResult:
    """Result of a single check."""
    name: str
    passed: bool
    message: str
    details: dict[str, Any]


def _split_sentences(text: str) -> list[str]:
    """Split text into sentences."""
    # Simple split on sentence-ending punctuation followed by space/newline
    sentences = re.split(r'(?<=[.!?])\s+', text.strip())
    return [s for s in sentences if s]


def _split_words(text: str) -> list[str]:
    """Split text into words."""
    return re.findall(r'\b\w+\b', text.lower())


def _get_ngrams(words: list[str], n: int) -> list[tuple[str, ...]]:
    """Get n-grams from word list."""
    return [tuple(words[i:i+n]) for i in range(len(words) - n + 1)]


def check_hook(script: str, max_words: int = 75) -> CheckResult:
    """Check hook in first ~30 seconds (~75 words @ 150 wpm).
    
    Requirements:
    - First 75 words contain question OR surprising number/contrast
    - Does NOT start with filler like "Today we will", "In this video"
    """
    words = _split_words(script)
    first_segment_words = words[:max_words]
    first_segment_text = " ".join(first_segment_words)
    first_sentence = _split_sentences(script)[0] if _split_sentences(script) else ""
    
    errors = []
    warnings = []
    
    # Check for filler opening
    filler_patterns = [
        r'^today we (will|are going to|explore|look at)',
        r'^in this (video|episode|documentary)',
        r'^welcome to',
        r'^hi (there|everyone|guys)',
        r'^hey (there|everyone)',
    ]
    first_lower = first_sentence.lower()
    for pattern in filler_patterns:
        if re.search(pattern, first_lower):
            errors.append(f"Opens with filler: '{first_sentence[:60]}...'")
            break
    
    # Check for hook signals in the FIRST SENTENCE (not just first N words)
    # The hook should be in the opening
    first_sentence_text = first_sentence.lower()
    has_question = '?' in first_sentence_text
    has_number = bool(re.search(r'\b\d+\b', first_sentence_text))
    has_contrast = any(w in first_sentence_text for w in 
                       ['but', 'however', 'yet', 'despite', 'although', 'unlike', 'surprising', 'shocking', 'unexpected'])
    
    hook_signals = []
    if has_question:
        hook_signals.append("question")
    if has_number:
        hook_signals.append("number")
    if has_contrast:
        hook_signals.append("contrast")
    
    # If no hook in first sentence, check first N words as fallback
    if not hook_signals and first_segment_text:
        has_question = '?' in first_segment_text
        has_number = bool(re.search(r'\b\d+\b', first_segment_text))
        has_contrast = any(w in first_segment_text for w in 
                           ['but', 'however', 'yet', 'despite', 'although', 'unlike', 'surprising', 'shocking', 'unexpected'])
        if has_question:
            hook_signals.append("question")
        if has_number:
            hook_signals.append("number")
        if has_contrast:
            hook_signals.append("contrast")
    
    if not hook_signals:
        warnings.append(f"No hook signal (question/number/contrast) in first {max_words} words")
    
    passed = len(errors) == 0
    # Include both errors and warnings in message
    if passed:
        message = "Hook check passed"
    else:
        message = "Hook check failed"
    all_messages = errors + warnings
    if all_messages:
        message += "; " + "; ".join(all_messages)
    
    return CheckResult(
        name="hook",
        passed=passed,
        message=message,
        details={
            "first_segment_words": len(first_segment_words),
            "hook_signals": hook_signals,
            "first_sentence": first_sentence[:100],
        }
    )


def check_chapters(script: str, min_sections: int = 3, 
                   min_words_per_section: int = 50, 
                   max_words_per_section: int = 500) -> CheckResult:
    """Check for chapter/section structure.
    
    Sections detected by:
    - Blank line separation
    - ALL CAPS headings
    - Numbered sections (1., 2., etc.)
    """
    # Split by blank lines
    sections = [s.strip() for s in script.split('\n\n') if s.strip()]
    
    # Also check for explicit headings
    heading_lines = []
    for line in script.split('\n'):
        line = line.strip()
        if re.match(r'^[A-Z][A-Z\s]{2,}$', line):  # ALL CAPS heading
            heading_lines.append(line)
        elif re.match(r'^\d+[\.\)]\s', line):  # Numbered
            heading_lines.append(line)
    
    num_sections = max(len(sections), len(heading_lines))
    
    errors = []
    warnings = []
    
    if num_sections < min_sections:
        errors.append(f"Only {num_sections} sections found, minimum {min_sections}")
    
    # Check section lengths
    section_words = [_split_words(s) for s in sections]
    for i, words in enumerate(section_words):
        count = len(words)
        if count < min_words_per_section:
            warnings.append(f"Section {i+1} too short: {count} words (min {min_words_per_section})")
        elif count > max_words_per_section:
            warnings.append(f"Section {i+1} too long: {count} words (max {max_words_per_section})")
    
    passed = len(errors) == 0
    # Include both errors and warnings in message
    if passed:
        message = "Chapter check passed"
    else:
        message = "Chapter check failed"
    all_messages = errors + warnings
    if all_messages:
        message += "; " + "; ".join(all_messages)
    
    return CheckResult(
        name="chapters",
        passed=passed,
        message=message,
        details={
            "num_sections": num_sections,
            "section_word_counts": [len(w) for w in section_words],
            "heading_lines": heading_lines[:5],
        }
    )


def check_open_loops(script: str, interval_words: int = 300) -> CheckResult:
    """Check for open loops/re-hooks every ~2 minutes (~300 words @ 150 wpm)."""
    words = _split_words(script)
    total_words = len(words)
    
    # Find question/teaser patterns
    loop_patterns = [
        r'\?',  # questions
        r'\b(but|however|yet|wait|surprisingly|unexpectedly|what if|imagine|picture this)\b',
        r'\b(coming up|next|later|soon|will|going to)\b.*?\b(reveal|show|tell|explain)\b',
    ]
    
    warnings = []
    loops_found = 0
    
    # Check each interval
    for start in range(0, total_words, interval_words):
        end = min(start + interval_words, total_words)
        segment = " ".join(words[start:end])
        
        has_loop = any(re.search(p, segment, re.IGNORECASE) for p in loop_patterns)
        if has_loop:
            loops_found += 1
        elif start > 0:  # Skip first segment (hook covers it)
            warnings.append(f"No re-hook/open loop in words {start}-{end}")
    
    passed = len(warnings) == 0
    message = "Open loop check passed" if passed else "Open loop check needs attention"
    if warnings:
        message += "; " + "; ".join(warnings[:3])  # Limit warnings
    
    return CheckResult(
        name="open_loops",
        passed=passed,
        message=message,
        details={
            "total_words": total_words,
            "intervals_checked": max(1, total_words // interval_words),
            "loops_found": loops_found,
            "missing_intervals": len(warnings),
        }
    )


def check_unsourced_numbers(script: str) -> CheckResult:
    """Flag numeric claims without [clm-N] or [src-N] markers."""
    # Find sentences with numbers
    sentences = _split_sentences(script)
    
    warnings = []
    numbers_found = 0
    unsourced = 0
    
    for i, sent in enumerate(sentences):
        # Find numbers (including decimals, percentages, years)
        numbers = re.findall(r'\b\d+(?:[.,]\d+)?%?\b', sent)
        if numbers:
            numbers_found += len(numbers)
            # Check for citation markers
            has_clm = bool(re.search(r'\[clm-\d+\]', sent, re.IGNORECASE))
            has_src = bool(re.search(r'\[src-\d+\]', sent, re.IGNORECASE))
            
            if not (has_clm or has_src):
                unsourced += 1
                warnings.append(f"Unsourced numeric claim in sentence {i+1}: '{sent[:80]}...'")
    
    passed = unsourced == 0
    message = "All numeric claims sourced" if passed else f"{unsourced} unsourced numeric claims"
    if warnings:
        message += "; " + "; ".join(warnings[:5])
    
    return CheckResult(
        name="unsourced_numbers",
        passed=passed,
        message=message,
        details={
            "sentences_with_numbers": numbers_found,
            "unsourced_count": unsourced,
        }
    )


def check_repetition(script: str, ngram_size: int = 4, max_occurrences: int = 2) -> CheckResult:
    """Check for repeated n-grams."""
    words = _split_words(script)
    ngrams = _get_ngrams(words, ngram_size)
    
    from collections import Counter
    counts = Counter(ngrams)
    
    warnings = []
    repeated = [(g, c) for g, c in counts.items() if c > max_occurrences]
    
    for gram, count in repeated[:10]:  # Limit output
        warnings.append(f"4-gram '{' '.join(gram)}' appears {count} times")
    
    passed = len(repeated) == 0
    message = "No excessive repetition" if passed else f"{len(repeated)} repeated 4-grams"
    if warnings:
        message += "; " + "; ".join(warnings[:5])
    
    return CheckResult(
        name="repetition",
        passed=passed,
        message=message,
        details={
            "total_4grams": len(ngrams),
            "unique_4grams": len(counts),
            "repeated_count": len(repeated),
        }
    )


def check_sentence_length(script: str, max_avg_words: float = 28.0) -> CheckResult:
    """Check average sentence length."""
    sentences = _split_sentences(script)
    if not sentences:
        return CheckResult("sentence_length", True, "No sentences", {})
    
    word_counts = [len(_split_words(s)) for s in sentences]
    avg_length = sum(word_counts) / len(word_counts)
    max_length = max(word_counts)
    
    warnings = []
    if avg_length > max_avg_words:
        warnings.append(f"Average sentence length {avg_length:.1f} words > {max_avg_words}")
    if max_length > max_avg_words * 2:
        warnings.append(f"Longest sentence {max_length} words")
    
    passed = len(warnings) == 0
    message = "Sentence length OK" if passed else "Sentence length too high"
    if warnings:
        message += "; " + "; ".join(warnings)
    
    return CheckResult(
        name="sentence_length",
        passed=passed,
        message=message,
        details={
            "num_sentences": len(sentences),
            "avg_words_per_sentence": round(avg_length, 1),
            "max_words_per_sentence": max_length,
        }
    )


WORDS_PER_MINUTE = 150
CTA_WINDOW_SECONDS = 60
CTA_EARLY_WORDS = WORDS_PER_MINUTE * CTA_WINDOW_SECONDS // 60


def check_cta_filler(script: str, early_words: int = CTA_EARLY_WORDS) -> CheckResult:
    """Check for CTA/filler in the first 60 seconds (150 words at 150 WPM)."""
    words = _split_words(script)
    early_segment = " ".join(words[:early_words]).lower()
    
    cta_patterns = [
        r'like and subscribe',
        r'subscribe (now|today)',
        r'hit (the )?like',
        r'smash (that )?like',
        r'comment below',
        r'follow (me|us)',
        r'turn on notifications',
        r'check out my',
        r'link in (bio|description)',
    ]
    
    warnings = []
    for pattern in cta_patterns:
        if re.search(pattern, early_segment):
            warnings.append(f"CTA/filler detected early: '{pattern}'")
    
    passed = len(warnings) == 0
    message = "No early CTA/filler" if passed else "Early CTA/filler detected"
    if warnings:
        message += "; " + "; ".join(warnings)
    
    return CheckResult(
        name="cta_filler",
        passed=passed,
        message=message,
        details={
            "early_words_checked": min(early_words, len(words)),
        }
    )


def run_all_checks(script: str) -> list[CheckResult]:
    """Run all checks and return results."""
    return [
        check_hook(script),
        check_chapters(script),
        check_open_loops(script),
        check_unsourced_numbers(script),
        check_repetition(script),
        check_sentence_length(script),
        check_cta_filler(script),
    ]
