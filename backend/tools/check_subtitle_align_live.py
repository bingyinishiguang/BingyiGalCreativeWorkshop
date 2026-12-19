"""Real-audio regression for subtitle_align2 (no network by default).

Examples (run from anywhere with the project Python):
  python backend/tools/check_subtitle_align_live.py
  python backend/tools/check_subtitle_align_live.py --voice ningning
  python backend/tools/check_subtitle_align_live.py --voice tianyin --generate

--generate uses the ALREADY RUNNING GPT-SoVITS api_v2 service on port 9880;
start that service with the selected voice's weights first. Existing raw WAVs
are reused. The expected field in cases.json is the human-checked Chinese
span for each Japanese clause, not a machine translation.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.request
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
ROOT = BACKEND.parent
sys.path.insert(0, str(BACKEND))

import subtitle_align2 as sa  # noqa: E402
from forge_export import _trim_voice_wav  # noqa: E402

DEFAULT_CASES = (ROOT / '文档' / '归档' / '交接记录-2026-11' / '验收记录' / '2026-11-23-字幕对齐实测' / 'cases.json')
VOICES = {
    'congyu': {
        'infix': '',
        'reference': r'F:\AI\参考音频\qianlianwanhua\congyu\mur001_024.ogg_0000000000_0000202240.wav',
        'prompt': '錆びようが、欠けようが、惚れようが、心力を借りれば万全の状態に戻すことができる。',
    },
    'ningning': {
        'infix': '.ningning',
        'reference': r'F:\AI\参考音频\monvdeyeyan\ningning\nen114_049.wav_0000000000_0000173440.wav',
        'prompt': 'もちろん構いませんよ。今度はオカケンのみんなで勉強会をするんですが。',
    },
    'tianyin': {
        'infix': '.tianyin',
        'reference': r'F:\AI\参考音频\tianshifenrao\tianyin\ama_117_0005.ogg_0000000000_0000241280.wav',
        'prompt': 'お兄の言いたいこともわかるけどさ、そこらへんは女の子特有のマウント合戦があるんですよ。',
    },
}


def generate(case, voice, raw_path: Path):
    if raw_path.exists():
        return
    payload = {
        'text': case['jp'], 'text_lang': 'ja',
        'ref_audio_path': voice['reference'], 'prompt_lang': 'ja',
        'prompt_text': voice['prompt'], 'text_split_method': 'cut5',
        'batch_size': 1, 'media_type': 'wav', 'streaming_mode': False,
        'seed': case['seed'], 'parallel_infer': True,
        'repetition_penalty': 1.35, 'sample_steps': 32,
        'fragment_interval': 0.1, 'speed_factor': 1.0,
    }
    request = urllib.request.Request(
        'http://127.0.0.1:9880/tts',
        data=json.dumps(payload, ensure_ascii=False).encode('utf-8'),
        headers={'Content-Type': 'application/json; charset=utf-8'})
    with urllib.request.urlopen(request, timeout=280) as response:
        audio = response.read()
    if not audio.startswith(b'RIFF'):
        raise RuntimeError('TTS did not return WAV: %r' % audio[:300])
    raw_path.write_bytes(audio)


def run_one(case, voice_name: str, out: Path, do_generate: bool):
    voice = VOICES[voice_name]
    infix = voice['infix']
    raw = out / f"{case['id']}{infix}.raw.wav"
    trimmed = out / f"{case['id']}{infix}.trimmed.wav"
    if do_generate:
        generate(case, voice, raw)
    if not raw.exists() and not trimmed.exists():
        raise FileNotFoundError(f'missing audio: {raw}')
    if not trimmed.exists():
        _trim_voice_wav(raw, trimmed)
    started = time.perf_counter()
    result = sa.align_subtitles(
        str(trimmed), case['jp'], case['cn'], names=case.get('names') or None)
    atoms = result['atoms']
    clause_spans = [sa.strip_cue_tail(''.join(atoms[i:k]))
                    for i, k in result['align_cuts'] if i < k]
    errors = [v for v in result['violations'] if v['severity'] == 'error']
    clause_exact = clause_spans == case['expected']
    srt_path = out / f"{case['id']}{infix}.srt"
    srt_path.write_text(result['srt'], encoding='utf-8')
    return {
        'id': case['id'], 'voice': voice_name,
        'duration': result['total'], 'clauseExact': clause_exact,
        'passed': clause_exact and not errors,
        'expected': case['expected'], 'clauseSpans': clause_spans,
        'alignCuts': result['align_cuts'], 'cues': result['cues'],
        'srt': str(srt_path), 'errors': errors,
        'warnings': [v for v in result['violations']
                     if v['severity'] != 'error'],
        'earCheck': result['ear_check'],
        'semanticReview': sum(c.get('semantic') == 'unverified'
                              for c in result['cues']),
        'timingSource': result['timing_source'],
        'elapsedMs': round((time.perf_counter() - started) * 1000, 1),
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--cases', type=Path, default=DEFAULT_CASES)
    parser.add_argument('--voice', choices=['all', *VOICES], default='all')
    parser.add_argument('--generate', action='store_true')
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    cases_path = args.cases.resolve()
    out = cases_path.parent
    cases = json.loads(cases_path.read_text(encoding='utf-8'))
    voices = list(VOICES) if args.voice == 'all' else [args.voice]
    if args.generate and len(voices) != 1:
        parser.error('--generate requires one --voice per running TTS service')
    items = []
    for voice_name in voices:
        for case in cases:
            infix = VOICES[voice_name]['infix']
            raw = out / f"{case['id']}{infix}.raw.wav"
            trimmed = out / f"{case['id']}{infix}.trimmed.wav"
            if not args.generate and not raw.exists() and not trimmed.exists():
                continue
            try:
                item = run_one(case, voice_name, out, args.generate)
            except Exception as exc:
                item = {'id': case['id'], 'voice': voice_name,
                        'passed': False, 'clauseExact': False,
                        'error': repr(exc)}
            items.append(item)
            print(f"{voice_name:8s} {case['id']:32s} "
                  f"{'PASS' if item['passed'] else 'FAIL'}", flush=True)
    summary = {
        voice: {
            'passed': sum(x['passed'] for x in items if x['voice'] == voice),
            'total': sum(x['voice'] == voice for x in items),
        } for voice in voices
    }
    report = {
        'passed': sum(x['passed'] for x in items), 'total': len(items),
        'byVoice': summary,
        'note': 'Sample regression only; unverified cues still require human ear review.',
        'items': items,
    }
    output = args.output or (out / 'validation.json')
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2),
                      encoding='utf-8')
    print(json.dumps({'passed': report['passed'], 'total': report['total'],
                      'byVoice': summary, 'report': str(output)},
                     ensure_ascii=False, indent=2))
    raise SystemExit(0 if report['passed'] == report['total'] and items else 1)


if __name__ == '__main__':
    main()
