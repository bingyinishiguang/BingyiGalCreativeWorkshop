"""HTTP endpoints for the background library and rough-cut workbench."""
from __future__ import annotations

import hashlib
import io
import json
import mimetypes
import os
import re
import shutil
import uuid
import wave
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

from PIL import Image

import file_dialog
from background_library import BackgroundLibrary, IMAGE_EXTENSIONS, VIDEO_EXTENSIONS
from rough_cut import RoughCut
from audio_library import AudioLibrary
from local_tts import LocalTTS
from script_voice import ScriptVoice
from subtitle_tools import read_text, parse_srt

POST_PATHS = {'/api/localtts/component-pick', '/api/localtts/component-select', '/api/backgrounds/pick', '/api/backgrounds/import', '/api/backgrounds/update',
              '/api/backgrounds/trash', '/api/backgrounds/restore', '/api/roughcut/save',
              '/api/roughcut/export', '/api/roughcut/options', '/api/audio/pick',
              '/api/audio/import','/api/audio/update','/api/audio/srt','/api/roughcut/subtitle-preset',
              '/api/roughcut/rename-sprite', '/api/composition/group-suggest', '/api/composition/group-save',
              '/api/composition/preset-save', '/api/composition/preset-apply',
              '/api/composition/preset-rename', '/api/composition/preset-delete', '/api/roughcut/build-script',
              '/api/localtts/settings', '/api/localtts/test', '/api/localtts/generate', '/api/localtts/pick', '/api/localtts/start', '/api/localtts/voice-select', '/api/localtts/voices-folder',
              '/api/timeline-voice/generate','/api/timeline-voice/preview','/api/timeline-voice/jobs','/api/timeline-voice/job-resume','/api/timeline-voice/job-stop','/api/roughcut/rebuild-preview',
              '/api/script/import','/api/script/pick','/api/script/upload','/api/script/preset','/api/script/generate','/api/script/stop','/api/script/take','/api/script/save',
'/api/roughcut/overlays-check'}

POST_PATHS.update('/api/assistant/' + action for action in ('settings', 'test', 'chat', 'pipeline', 'cancel'))
POST_PATHS.update(('/api/localtts/trash', '/api/localtts/restore'))
POST_PATHS.update('/api/assistant/' + action for action in ('manuscript-pick', 'manuscript-preview', 'manuscript-apply', 'normalize-subtitles'))
POST_PATHS.update('/api/existing-draft/' + action for action in ('pick', 'load', 'preview', 'normalize', 'save', 'chat', 'progress-save', 'progress-backup', 'recovery-list', 'recovery-preview', 'style-info', 'style-preview', 'preset-save', 'detect-install'))
POST_PATHS.update('/api/existing-draft/' + action for action in ('relink-preview', 'relink-save', 'character-info', 'character-plan', 'character-plan-local', 'character-save'))
POST_PATHS.update('/api/ai-chat/' + action for action in ('send',))
POST_PATHS.update('/api/forge-project/' + action for action in ('new', 'save', 'delete', 'import', 'pick-folder'))
POST_PATHS.update('/api/draft-publishing/' + action for action in ('options', 'pick-directory'))
POST_PATHS.add('/api/localtts/purge-takes')
POST_PATHS.add('/api/localtts/close')
POST_PATHS.add('/api/forge-subtitle/analyze')
POST_PATHS.add('/api/forge-cast/rename')
POST_PATHS.add('/api/forge-cast/label')
POST_PATHS.add('/api/forge-assets/card')
POST_PATHS.add('/api/forge-assets/batch')
POST_PATHS.add('/api/forge-export/draft')
POST_PATHS.add('/api/forge-export/plan')
POST_PATHS.add('/api/forge-export/open-folder')
POST_PATHS.add('/api/forge-voice/whole')
POST_PATHS.add('/api/forge-voice/whole-import')
POST_PATHS.add('/api/forge-script/pick-text')
POST_PATHS.update(('/api/update/check', '/api/update/open', '/api/update/download/start',
                   '/api/update/install', '/api/feedback/record', '/api/feedback/flush',
                   '/api/feedback/settings'))
# 独立工具页（不走项目）：语音合成复用 localtts.generate 的 takes 存储，
# 字幕对齐复用 _trimmed_wav + /api/forge-subtitle/analyze 的 jp 分支。
POST_PATHS.update(('/api/voice-synth/adopt',
                   '/api/voice-synth/save',
                   '/api/subtitle-align/pick-audio', '/api/subtitle-align/analyze',
                   '/api/subtitle-align/recognize', '/api/subtitle-align/upload',
                   '/api/subtitle-align/export-srt'))
POST_PATHS.update('/api/emoji-story/' + action for action in
                  ('root', 'favorite', 'reveal', 'analyze', 'draft', 'import-audio',
                   'import-text', 'split-audio', 'transcribe', 'align-whole', 'edge-tts',
                   'ai-status', 'ai-learn', 'ai-plan', 'ai-arrange', 'ai-reject', 'ai-test'))
POST_PATHS.update('/api/douyin-emoji/' + action for action in
                  ('login', 'logout', 'list', 'download', 'open-folder', 'open-login',
                   'import-library'))
POST_PATHS.update(('/api/douyin-emoji/login-window/start',
                   '/api/douyin-emoji/login-window/status',
                   '/api/douyin-emoji/login-window/cancel'))

AUDIO_EXTENSIONS = {'.wav', '.mp3', '.m4a', '.flac', '.ogg'}

SCRIPT_UPLOAD_MAX_BYTES = 10_500_000  # 上传体上限：docx 10MB + multipart 头尾开销
AUDIO_UPLOAD_MAX_BYTES = 210_000_000  # 单段配音上限 200MB + multipart 头尾开销


def parse_multipart_file(body: bytes, content_type: str):
    """解析 multipart/form-data，返回 (filename, content)。

    只取第一个 name="file" 的部分；不是 multipart、没有文件、文件名为空都报中文错。
    标准库没有可用的 multipart 解析（cgi 在 Python 3.13 已移除），这里只按
    RFC 7578 的最小子集手写：boundary 分段 + Content-Disposition 头。
    """
    boundary = None
    for part in (content_type or '').split(';'):
        part = part.strip()
        if part.lower().startswith('boundary='):
            boundary = part.split('=', 1)[1].strip().strip('"')
            break
    if not boundary or 'multipart/form-data' not in (content_type or '').lower():
        raise ValueError('请用表单上传文件')
    delimiter = b'--' + boundary.encode('ascii', 'ignore')
    for chunk in body.split(delimiter):
        if chunk.startswith(b'\r\n'):
            chunk = chunk[2:]
        elif chunk.startswith(b'\n'):
            chunk = chunk[1:]
        if not chunk or chunk == b'--':
            continue
        head, sep, content = chunk.partition(b'\r\n\r\n')
        if not sep:
            continue
        if content.endswith(b'\r\n'):
            content = content[:-2]
        headers = head.decode('utf-8', 'replace')
        if 'name="file"' not in headers:
            continue
        match = re.search(r'filename="([^"]*)"', headers)
        filename = match.group(1) if match else ''
        if not filename:
            raise ValueError('请选择要上传的文件')
        return filename, content
    raise ValueError('没有收到文件，请重新选择')


def import_uploaded_script(scriptvoice, upload_root, filename, content):
    """浏览器上传的剧本文件：只认 .txt / .docx，存临时文件走现有 import_script 解析，用完删除。

    不自己重写解析：txt/docx 的读法（编码、docx 解包）和 parse_script 都在
    script_import 里，上传只是换一条把文件送到服务端的路。
    """
    suffix = Path(filename).suffix.lower()
    if suffix not in ('.txt', '.docx'):
        raise ValueError('只支持 TXT 或 DOCX 文件')
    if len(content) > 10_000_000:
        raise ValueError('文件最多 10 MB')
    root = Path(upload_root)
    root.mkdir(parents=True, exist_ok=True)
    tmp = root / (uuid.uuid4().hex + suffix)
    try:
        tmp.write_bytes(content)
        return scriptvoice.import_script({'path': str(tmp)})
    finally:
        try:
            tmp.unlink()
        except OSError:
            pass


class ProductionAPI:
    def __init__(self, data_dir, output_root, sprites, recover=None):
        self.backgrounds = BackgroundLibrary(output_root / 'Backgrounds')
        self.audio = AudioLibrary(output_root / 'Audio')
        self.cut = RoughCut(data_dir / 'RoughCut', self.backgrounds, sprites, self.audio)
        from ai_subtitle_assistant import SubtitleAssistant
        self.assistant = SubtitleAssistant(data_dir / 'SubtitleAssistant', self.cut, self.audio)
        from existing_draft import ExistingDraftEditor
        self.existing_drafts = ExistingDraftEditor(data_dir / 'ExistingDraftEdits')
        from draft_publish import DraftPublisher
        self.draft_publisher = DraftPublisher(data_dir / 'DraftPublishing',self.existing_drafts)
        from draft_video_tools import DraftVideoTools
        self.draft_video = DraftVideoTools(self.existing_drafts)
        from ai_chat import AIChat
        self.ai_chat=AIChat()
        self.localtts = LocalTTS(data_dir / 'LocalTTS',self.audio)
        self.scriptvoice = ScriptVoice(data_dir / 'ScriptVoice',self.localtts)
        from timeline_voice import TimelineVoice
        self.timelinevoice=TimelineVoice(self.cut,self.localtts)
        from timeline_voice_jobs import TimelineVoiceJobs
        self.timelinevoicejobs=TimelineVoiceJobs(data_dir / 'TimelineVoiceJobs',self.timelinevoice)
        from composition_library import CompositionLibrary
        self.composition = CompositionLibrary(self.cut.root,sprites,recover)
        from forge_project import ForgeProject
        self.forge_project = ForgeProject(data_dir / 'Projects')
        from update_feedback import FeedbackTracker
        import app_paths
        self.update_feedback = FeedbackTracker(
            data_dir / 'UpdateFeedback', app_paths.brand().get('version') or '0.0.0')
        # 字幕对齐独立页：修过音 wav 的播放 token（内存 dict，uuid hex → 路径），
        # 照 pause-cleanup 的 outputs 模式；服务重启即失效。
        self.subtitle_align_media = {}
        from emoji_story import EmojiStory
        self.emoji_story = EmojiStory(data_dir / 'EmojiStory')
        from emoji_arrange import EmojiArrange
        self.emoji_arrange = EmojiArrange(self.emoji_story, self.assistant)
        from douyin_emoji import DouyinEmoji
        self.douyin_emoji = DouyinEmoji(data_dir / 'DouyinEmoji')

    def script_upload(self, content_type, body):
        """POST /api/script/upload：浏览器 file input 上传的剧本文件（multipart）。

        和 /api/script/import 一样的解析结果；不走 JSON 那条路，
        sprite_composer 的 _do_post 里有单独的分支调这里。
        """
        if len(body) > SCRIPT_UPLOAD_MAX_BYTES:
            raise ValueError('文件太大，最多 10 MB')
        filename, content = parse_multipart_file(body, content_type)
        return import_uploaded_script(
            self.scriptvoice, self.scriptvoice.root / 'uploads', filename, content)

    def audio_upload(self, content_type, body):
        """POST /api/emoji-story/import-audio：导入外部配音（multipart）。

        只收音频，转成 16-bit PCM WAV 后落到 EmojiStory/imported-audio/，
        返回 audioId；不把上传的文件名当路径用。
        """
        if len(body) > AUDIO_UPLOAD_MAX_BYTES:
            raise ValueError('音频太大，最多 200 MB')
        filename, content = parse_multipart_file(body, content_type)
        return self.emoji_story.import_audio(filename, content)

    def story_text_upload(self, content_type, body):
        """POST /api/emoji-story/import-text：把稿子文件读成纯文本交回前端。

        txt/docx 的读法沿用 script_import.document_text（同一套编码探测和 docx 解包），
        这里只管接住上传、落临时文件、读完删掉，不把文件名当路径用。
        """
        if len(body) > SCRIPT_UPLOAD_MAX_BYTES:
            raise ValueError('稿子太大，最多 10 MB')
        filename, content = parse_multipart_file(body, content_type)
        suffix = Path(filename).suffix.lower()
        if suffix not in ('.txt', '.docx'):
            raise ValueError('只支持 TXT 或 DOCX 稿子')
        from script_import import document_text
        root = self.emoji_story.root / 'imported-text'
        root.mkdir(parents=True, exist_ok=True)
        tmp = root / (uuid.uuid4().hex + suffix)
        try:
            tmp.write_bytes(content)
            text = document_text(tmp)
        finally:
            try:
                tmp.unlink()
            except OSError:
                pass
        text = (text or '').strip()
        if not text:
            raise ValueError('这份稿子里没有字')
        return {'name': filename, 'text': text, 'chars': len(text)}

    def post(self, handler, path, payload):
        if path == '/api/update/check':
            # 启动更新：这里只查；前端拿到 available 后挂强制更新页，
            # 下载/校验/安装走下面三个路由。查失败只回 error，不拦启动。
            handler.send_json(self.update_feedback.check())
        elif path == '/api/update/open':
            # 打开上次检查里服务器给出的下载页；地址不从前端传，避免任意跳转。
            handler.send_json(self.update_feedback.open_download())
        elif path == '/api/update/download/start':
            handler.send_json(self.update_feedback.downloader.start())
        elif path == '/api/update/install':
            handler.send_json(self.update_feedback.downloader.install())
        elif path.startswith('/api/feedback/'):
            action = path.rsplit('/', 1)[-1]
            if action == 'record':
                handler.send_json({'counts': self.update_feedback.record(payload.get('event'))})
            elif action == 'flush':
                handler.send_json(self.update_feedback.flush())
            elif action == 'settings':
                # R34：接线时填 VPS 地址用（updateUrl / feedbackUrl）；enabled 照旧可单独改。
                # 三个键至少传一个；地址不填就还是空串，不会自己编地址。
                if 'enabled' not in payload and 'updateUrl' not in payload and 'feedbackUrl' not in payload:
                    raise ValueError('请传 enabled、updateUrl 或 feedbackUrl')
                if 'updateUrl' in payload or 'feedbackUrl' in payload:
                    self.update_feedback.set_urls(payload.get('updateUrl'), payload.get('feedbackUrl'))
                if 'enabled' in payload:
                    handler.send_json(self.update_feedback.set_enabled(payload.get('enabled')))
                else:
                    handler.send_json(self.update_feedback.status())
            else:
                return False
        elif path.startswith('/api/forge-project/'):
            name = path.rsplit('/', 1)[-1]
            if name == 'import':
                from forge_import import scan_episode
                handler.send_json(scan_episode(payload.get('path')))
            elif name == 'pick-folder':
                from app_settings import browse_for_directory
                chosen = browse_for_directory(payload.get('title') or '选择节目目录（里面应有 Material/视频脚本.txt）',
                                              payload.get('initial') or None)
                handler.send_json({'path': chosen or ''})
            else:
                action = {'new': lambda: self.forge_project.new(payload),
                          'save': lambda: self.forge_project.save(payload),
                          'delete': lambda: self.forge_project.delete(payload.get('id'))}.get(name)
                if action is None:
                    return False
                handler.send_json(action())
        elif path.startswith('/api/ai-chat/'):
            # AI 聊天代理：Key 随请求传入，服务端不落盘、不记录。
            handler.send_json(self.ai_chat.send(payload))
        elif path.startswith('/api/draft-publishing/'):
            if path.endswith('/options'):handler.send_json(self.draft_publisher.options(payload))
            else:
                from app_settings import browse_for_directory
                handler.send_json(dict(directory=browse_for_directory('选择剪映草稿根目录',payload.get('directory')) or None))
        elif path == '/api/existing-draft/pick':
            paths = file_dialog.browse_for_images('选择已有剪映草稿 draft_content.json', file_filter='剪映草稿\0draft_content.json\0\0')
            handler.send_json({'path': paths[0] if paths else None})
        elif path.startswith('/api/existing-draft/'):
            actions = {'load':self.existing_drafts.load,'preview':self.existing_drafts.preview,'normalize':self.existing_drafts.normalize,'save':self.existing_drafts.save,
                       'relink-preview': self.draft_video.relink_preview, 'relink-save': self.draft_video.relink_save,
                       'character-info': self.draft_video.character_info,
                       'character-plan': lambda value: self.draft_video.character_plan(value, self.assistant.model(value.get('modelId'))),
                       'character-plan-local': self.draft_video.character_plan_local,
                       'character-save': self.draft_video.character_save,
                       'progress-save':self.existing_drafts.progress_save,
                       'progress-backup':self.existing_drafts.progress_backup,
                       'recovery-list':self.existing_drafts.recovery_list,'recovery-preview':self.existing_drafts.recovery_preview,
                       'style-info':lambda value:self.existing_drafts.style_info(value,allow_missing_font=True),'style-preview':self.existing_drafts.style_preview,'preset-save':self.existing_drafts.preset_save,
                       'detect-install': self.existing_drafts.detect_install,
                       'chat':lambda value:self.existing_drafts.chat(value,self.assistant.model(value.get('modelId')))}
            action = actions.get(path.rsplit('/',1)[-1])
            if action is None:return False
            result=action(payload)
            if path.rsplit('/',1)[-1] in ('save','relink-save','character-save'):
                result=self.publish_draft(payload,result)
            handler.send_json(result)
        elif path == '/api/assistant/manuscript-pick':
            paths = file_dialog.browse_for_images('选择作者原稿 TXT', file_filter='作者原稿\0*.txt\0\0')
            if paths:
                from manuscript_review import validate_manuscript
                source = Path(paths[0])
                if source.suffix.lower() != '.txt':
                    raise ValueError('请选择 TXT 原稿文件')
                handler.send_json({'text': validate_manuscript(read_text(source)), 'name': source.name})
            else:
                handler.send_json({'text': None})
        elif path.startswith('/api/assistant/'):
            actions = {'settings': self.assistant.save_settings, 'test': self.assistant.test,
                       'chat': self.assistant.chat, 'pipeline': self.assistant.pipeline,
                       'cancel': self.assistant.cancel,
                       'manuscript-preview': self.assistant.manuscript_preview,
                       'manuscript-apply': self.assistant.manuscript_apply,
                       'normalize-subtitles': self.assistant.normalize_subtitles}
            action = actions.get(path.rsplit('/', 1)[-1])
            if action is None:
                return False
            handler.send_json(action(payload))
        elif path == '/api/roughcut/overlays-check':
            from cut_overlays import normalize_overlays
            from rough_cut import number
            handler.send_json({'overlays':normalize_overlays(payload.get('overlays'), self.backgrounds, number)})
        elif path.startswith('/api/composition/'):
            actions={'group-suggest':lambda:self.composition.suggest(payload.get('ids')),
                     'group-save':lambda:self.composition.save_group(payload),
                     'preset-save':lambda:self.composition.save_preset(payload),
                     'preset-apply':lambda:self.composition.apply_preset(payload),
                     'preset-rename':lambda:self.composition.rename_preset(payload),
                     'preset-delete':lambda:self.composition.delete_preset(payload.get('id'))}
            action=actions.get(path.rsplit('/',1)[-1])
            if not action:return False
            handler.send_json(action() or {'ok':True})
        elif path == '/api/timeline-voice/jobs':
            handler.send_json(self.timelinevoicejobs.start(payload))
        elif path == '/api/timeline-voice/job-resume':
            handler.send_json(self.timelinevoicejobs.resume(payload))
        elif path == '/api/timeline-voice/job-stop':
            handler.send_json(self.timelinevoicejobs.stop(payload))
        elif path == '/api/timeline-voice/generate':
            handler.send_json(self.timelinevoice.generate(payload))
        elif path == '/api/timeline-voice/preview':
            handler.send_json(self.timelinevoice.preview(payload))
        elif path == '/api/audio/pick':
            handler.send_json({'paths':file_dialog.browse_for_images('导入配音、BGM 或音效',file_filter='音频\0*.mp3;*.wav;*.m4a;*.aac;*.flac;*.ogg;*.wma\0\0')})
        elif path == '/api/audio/import':
            paths = payload.get('paths')
            if not isinstance(paths,list) or not 1 <= len(paths) <= 200:
                raise ValueError('一次请选择 1–200 个音频')
            results = []
            for source in paths:
                try:
                    results.append({'source':Path(source).name,**self.audio.import_file(source)})
                except (ValueError,OSError) as error:
                    results.append({'source':Path(source).name,'error':str(error)})
            handler.send_json({'results':results})
        elif path == '/api/audio/update':
            handler.send_json(self.audio.update(payload))
        elif path == '/api/audio/srt':
            paths = file_dialog.browse_for_images('选择对应 SRT 字幕',file_filter='字幕\0*.srt\0\0')
            handler.send_json({'cues':parse_srt(read_text(paths[0])) if paths else None})
        elif path == '/api/script/import':
            handler.send_json(self.scriptvoice.import_script(payload))
        elif path == '/api/script/save':
            handler.send_json(self.scriptvoice.save_plan(payload))
        elif path == '/api/script/pick':
            handler.send_json({'paths':file_dialog.browse_for_images('选择 TXT / DOCX 剧本',file_filter='剧本\0*.txt;*.docx\0\0')})
        elif path == '/api/script/preset':
            handler.send_json(self.scriptvoice.capture(payload))
        elif path == '/api/script/generate':
            handler.send_json(self.scriptvoice.start(payload))
        elif path == '/api/script/stop':
            handler.send_json(self.scriptvoice.cancel(payload))
        elif path == '/api/script/take':
            handler.send_json(self.scriptvoice.select_take(payload))
        elif path == '/api/localtts/component-pick':
            from app_settings import browse_for_directory
            folder=browse_for_directory('选择外置配音组件文件夹')
            handler.send_json(self.localtts.select_component(folder) if folder else {'cancelled':True})
        elif path == '/api/localtts/component-select':
            handler.send_json(self.localtts.select_component(payload.get('root')))
        elif path == '/api/localtts/voice-select':
            handler.send_json(self.localtts.select_voice(payload.get('id')))
        elif path == '/api/localtts/voices-folder':
            if os.name=='nt':os.startfile(str(self.localtts.voices.root.resolve()))
            handler.send_json({'folder':str(self.localtts.voices.root.resolve())})
        elif path == '/api/localtts/settings':
            handler.send_json(self.localtts.save(payload))
        elif path == '/api/localtts/test':
            handler.send_json(self.localtts.test())
        elif path == '/api/localtts/generate':
            handler.send_json(self.localtts.generate(payload))
        elif path == '/api/localtts/purge-takes':
            handler.send_json(self.localtts.purge_takes(payload.get('ids')))
        elif path == '/api/forge-subtitle/analyze':
            audio = str(payload.get('path') or '').strip()
            if not audio and payload.get('takeId'):
                audio = str(self.localtts.file(str(payload['takeId'])))
            trim_info = None
            if not audio and payload.get('project') and payload.get('row'):
                # 项目行：先修音（去 filler + 尾静音），再在修过音的 wav 上从 0 计时。
                # path/takeId 的老路子不动（不修音），老调用方行为不变。
                audio, trim_info = self._trimmed_row_wav(str(payload['project']), str(payload['row']))
                audio = str(audio)
            elif not audio and payload.get('project') and payload.get('whole'):
                # 口播整段：同上，修音缓存是 trim/whole.wav。
                audio, trim_info = self._trimmed_whole_wav(str(payload['project']))
                audio = str(audio)
            from forge_subtitle import analyze
            jp_text = str(payload.get('jpText') or '').strip()
            zh_text = payload.get('text') or ''
            if jp_text:
                # 双语：日语原文定时间轴（它和语音一一对应，切得最准），中文贴上去。
                # 直接拿中文切日语音频的话，第 N 条中文字幕可能对应日语第 N+1 句。
                from forge_bilingual import align_cues
                jp_cues = analyze(audio, jp_text)
                aligned = align_cues(jp_cues['cues'], jp_text, zh_text)
                aligned['duration'] = jp_cues.get('duration')
                aligned['segments'] = jp_cues.get('segments')
                # 原始日语 cue（没经过 align_cues 的短句合并）：前端按它 1:1 配中文，
                # aligned['cues'] 的中文配对会把"主人，"并进下一句，不能用。
                aligned['jpCues'] = jp_cues.get('cues')
                aligned['segmentSpans'] = jp_cues.get('segmentSpans')
                aligned['finePauses'] = jp_cues.get('finePauses')
                if trim_info:
                    aligned['trim'] = trim_info
                handler.send_json(aligned)
            else:
                result = analyze(audio, zh_text)
                if trim_info:
                    result['trim'] = trim_info
                handler.send_json(result)
        elif path == '/api/voice-synth/adopt':
            handler.send_json(self.voice_synth_adopt(payload))
        elif path == '/api/voice-synth/save':
            handler.send_json(self.voice_synth_save(payload))
        elif path == '/api/subtitle-align/pick-audio':
            handler.send_json(self.subtitle_align_pick_audio(payload))
        elif path == '/api/subtitle-align/recognize':
            handler.send_json(self.subtitle_align_recognize(payload))
        elif path == '/api/subtitle-align/export-srt':
            handler.send_json(self.subtitle_align_export_srt(payload))
        elif path == '/api/subtitle-align/analyze':
            handler.send_json(self.subtitle_align_analyze(payload))
        elif path == '/api/forge-cast/rename':
            from forge_cast import rename_portrait
            handler.send_json(rename_portrait(payload.get('path'), payload.get('expression')))
        elif path == '/api/forge-cast/label':
            from forge_cast import label
            handler.send_json(label(payload.get('work'), payload.get('role'), payload.get('file'),
                                    payload.get('expression'), payload.get('note') or ''))
        elif path == '/api/forge-assets/card':
            import asset_archive
            kind = payload.get('kind')
            key = payload.get('key')
            if kind == 'sprite':
                # 立绘不在素材目录里，用立绘库自己的校验（同样挡路径穿越）
                from forge_cast import verify_key
                verify_key(key)
            else:
                from forge_assets import resolve_key
                resolve_key(kind, key, payload.get('root') or None)      # 键必须指向真实存在的素材
            handler.send_json(asset_archive.update(kind, key, payload.get('patch') or {}))
        elif path == '/api/forge-assets/batch':
            import asset_archive
            from forge_assets import resolve_key
            kind = payload.get('kind')
            keys = payload.get('keys') or []
            if not isinstance(keys, list):
                raise ValueError('keys 必须是列表')
            # 逐个验真实存在再写：宁可整批拒掉，也不要往档案里塞指向空气的键
            for key in keys[:500]:
                if kind == 'sprite':
                    from forge_cast import verify_key
                    verify_key(key)
                else:
                    resolve_key(kind, key, payload.get('root') or None)
            handler.send_json(asset_archive.update_many(kind, keys, payload.get('patch') or {}))
        elif path == '/api/forge-voice/whole':
            from forge_whole_tts import synthesize_whole
            text = str(payload.get('text') or '').strip()
            if not text:
                raise ValueError('文案是空的')
            from pathlib import Path as _Path
            base = _Path(str(self.localtts.root)) / 'whole'
            base.mkdir(parents=True, exist_ok=True)
            stamp = __import__('datetime').datetime.now().strftime('%Y%m%d-%H%M%S')

            def generate(chunk, index, chunk_dir):
                take = self.localtts.generate({**payload.get('voice', {}), 'text': chunk})
                return str(self.localtts.file(str(take['id'])))

            device = ''
            try:
                device = str(self.localtts.settings().get('device') or '')
            except Exception:
                device = ''
            handler.send_json(synthesize_whole(text, generate, base / f'口播-{stamp}.wav', device=device))
        elif path == '/api/forge-voice/whole-import':
            # 用户在外部软件（如 TTS 工具）生成好的整段口播音频，直接绑定，跳过合成。
            # payload.paths 直传路径（程序化/自动化用）；不传则弹文件对话框。
            import shutil
            from forge_whole_tts import duration_of
            paths = payload.get('paths')
            if not isinstance(paths, list) or not paths:
                paths = file_dialog.browse_for_images('选择已生成的口播音频', file_filter='音频\0*.wav;*.mp3;*.m4a;*.flac;*.ogg\0\0')
            if not paths:
                handler.send_json({'cancelled': True})
            else:
                source = Path(str(paths[0]))
                if not source.is_file():
                    raise ValueError('音频文件不存在：' + str(source))
                base = Path(str(self.localtts.root)) / 'whole'
                base.mkdir(parents=True, exist_ok=True)
                stamp = __import__('datetime').datetime.now().strftime('%Y%m%d-%H%M%S')
                dest = base / f'口播-导入-{stamp}{source.suffix.lower()}'
                shutil.copy2(source, dest)
                try:
                    duration = round(duration_of(dest), 3)
                except Exception:
                    duration = 0.0
                handler.send_json({'path': str(dest), 'duration': duration, 'chunks': 1})
        elif path == '/api/forge-script/pick-text':
            # payload.path 直传（程序化/自动化用）；不传则弹文件对话框。
            source = payload.get('path')
            if source:
                source = Path(str(source))
                if not source.is_file():
                    raise ValueError('文件不存在：' + str(source))
                handler.send_json({'text': read_text(source), 'name': source.name})
            else:
                paths = file_dialog.browse_for_images('选择口播文案 TXT', file_filter='文案\0*.txt\0\0')
                if paths:
                    source = Path(paths[0])
                    handler.send_json({'text': read_text(source), 'name': source.name})
                else:
                    handler.send_json({'text': None})
        elif path.startswith('/api/douyin-emoji/'):
            action = path.rsplit('/', 1)[-1]
            if path == '/api/douyin-emoji/login-window/start':
                handler.send_json(self.douyin_emoji.start_login_window())
            elif path == '/api/douyin-emoji/login-window/status':
                handler.send_json(self.douyin_emoji.login_window_status(payload.get('job')))
            elif path == '/api/douyin-emoji/login-window/cancel':
                handler.send_json(self.douyin_emoji.cancel_login_window(payload.get('job')))
            elif action == 'login':
                handler.send_json(self.douyin_emoji.login(payload.get('cookie')))
            elif action == 'logout':
                handler.send_json(self.douyin_emoji.logout())
            elif action == 'list':
                handler.send_json(self.douyin_emoji.fetch())
            elif action == 'download':
                ids = payload.get('ids')
                if ids is not None and not isinstance(ids, list):
                    raise ValueError('ids 要是列表')
                result = self.douyin_emoji.download(ids, payload.get('folder'))
                if payload.get('includeInStory', True):
                    try:
                        result['library'] = self.emoji_story.import_files(result.get('files') or [])
                    except Exception as error:  # noqa: BLE001
                        # 下载已经落盘，不能因为素材库不可用把整次下载判失败。
                        result['library'] = {'imported': 0, 'error': str(error)}
                handler.send_json(result)
            elif action == 'import-library':
                folder = Path(str(payload.get('folder') or '').strip() or self.douyin_emoji.default_folder()).expanduser()
                manifest = folder / 'manifest.json'
                if not manifest.is_file():
                    raise ValueError('这个文件夹里没有下载记录，先下载一次')
                try:
                    data = json.loads(manifest.read_text(encoding='utf-8'))
                except Exception as error:  # noqa: BLE001
                    raise ValueError('下载记录读不出来，重新下载一次') from error
                result = self.emoji_story.import_files(data.get('files') or [])
                result['scan'] = self.emoji_story.scan()
                handler.send_json(result)
            elif action == 'open-folder':
                handler.send_json(self.douyin_emoji.open_folder(payload.get('folder')))
            elif action == 'open-login':
                handler.send_json(self.douyin_emoji.open_login())
            else:
                return False
        elif path.startswith('/api/emoji-story/'):
            action = path.rsplit('/', 1)[-1]
            if action == 'root':
                handler.send_json(self.emoji_story.set_root(payload.get('root')))
            elif action == 'favorite':
                handler.send_json(self.emoji_story.favorite(payload.get('id'), payload.get('favorite') is True))
            elif action == 'reveal':
                # 素材库预览里“在文件夹中显示这一张”：在资源管理器里选中文件，
                # 起不来资源管理器就退回只打开所在文件夹。路径只认库内的（resolve 挡目录穿越）。
                target = self.emoji_story.resolve(payload.get('id'))
                if os.name != 'nt':
                    raise ValueError('打开文件夹目前仅支持 Windows')
                opened = False
                try:
                    import subprocess
                    subprocess.Popen(['explorer', f'/select,{target}'])
                    opened = True
                except Exception:  # noqa: BLE001
                    opened = False
                if not opened:
                    os.startfile(target.parent)
                handler.send_json({'path': str(target), 'selected': opened})
            elif action == 'ai-status':
                handler.send_json(self.emoji_arrange.status())
            elif action == 'ai-learn':
                handler.send_json(self.emoji_arrange.learn(payload.get('limit') or 72))
            elif action == 'ai-arrange':
                handler.send_json(self.emoji_arrange.arrange(payload))
            elif action == 'ai-plan':
                handler.send_json(self.emoji_arrange.plan(payload))
            elif action == 'ai-reject':
                handler.send_json(self.emoji_arrange.reject(payload.get('id')))
            elif action == 'ai-test':
                handler.send_json(self.emoji_arrange.probe())
            elif action == 'analyze':
                take_id = str(payload.get('takeId') or '').strip()
                audio_id = str(payload.get('audioId') or '').strip()
                text = str(payload.get('text') or '').strip()
                if not text:
                    raise ValueError('缺少段落文字')
                if take_id:
                    source = Path(self.localtts.file(take_id))
                elif audio_id:
                    source = self.emoji_story.audio_path(audio_id)
                else:
                    raise ValueError('缺少配音')
                trim_dir = self.emoji_story.root / 'trim'
                trim_dir.mkdir(parents=True, exist_ok=True)
                cache_name = f'{take_id}.wav' if take_id else f'audio-{audio_id}'
                trimmed, trim_info = self._trimmed_wav(source, trim_dir / cache_name)
                from forge_subtitle import analyze
                result = analyze(str(trimmed), text)
                result['trim'] = trim_info
                result['mediaUrl'] = ('/api/localtts/media?id=' + quote(take_id)) if take_id else (
                    '/api/emoji-story/audio?id=' + quote(audio_id))
                handler.send_json(result)
            elif action == 'split-audio':
                texts = payload.get('texts')
                if not isinstance(texts, list):
                    raise ValueError('请先拆出故事段落')
                handler.send_json(self.emoji_story.split_rows(payload.get('audioId'), texts))
            elif action == 'transcribe':
                handler.send_json(self.emoji_story.transcribe_rows(payload.get('audioId')))
            elif action == 'align-whole':
                handler.send_json(self.emoji_story.align_whole(
                    payload.get('texts'), payload.get('audioId'), payload.get('segments')))
            elif action == 'edge-tts':
                handler.send_json(self.emoji_story.synthesize_edge_tts(
                    payload.get('text'), payload.get('voice'), payload.get('rate'), payload.get('pitch')))
            elif action == 'draft':
                from forge_export import build, detect_install
                from forge_draft import draft_root
                draft_type = str(payload.get('draftType') or 'emoji-story').strip()
                if draft_type != 'emoji-story':
                    raise ValueError('这个草稿类型还没接，先选「表情包讲故事」')
                if payload.get('whole'):
                    project = self.emoji_story.project_whole(
                        payload.get('rows'), payload.get('audioId'))
                else:
                    project = self.emoji_story.project(payload.get('rows'))
                destination = str(payload.get('destination') or '').strip()
                if not destination:
                    root = draft_root()
                    destination = str(root) if root else ''
                subtitle_size = payload.get('subtitleSize', 6)
                if subtitle_size not in (5, 6, 7, '5', '6', '7'):
                    raise ValueError('字幕字号只能是 5、6 或 7')
                # 表情大小：不传就按默认 0.92，传了就夹到 0.1–1.2
                emoji_scale = payload.get('emojiScale')
                if emoji_scale not in (None, ''):
                    try:
                        emoji_scale = float(emoji_scale)
                    except (TypeError, ValueError):
                        raise ValueError('表情大小得是数字，例如 0.92')
                    if not 0.1 <= emoji_scale <= 1.2:
                        raise ValueError('表情占比要在 10% 到 120% 之间')
                options = {
                    'draftDirectory': destination,
                    'name': payload.get('name') or '表情包讲故事',
                    'install': payload.get('install') or detect_install(),
                    'includeSprites': False,
                    'includeCards': False,
                    'includeProps': True,
                    'includeSfx': False,
                    'exportMode': 'template',
                    'subtitleSize': int(subtitle_size),
                }
                if emoji_scale not in (None, ''):
                    options['emojiScale'] = emoji_scale

                def row_audio(row):
                    audio = row.get('audio') or {}
                    if audio.get('takeId'):
                        return str(self.localtts.file(str(audio['takeId'])))
                    if audio.get('path'):
                        return str(Path(str(audio['path'])))
                    raise ValueError('这一段没有配音文件')

                handler.send_json(build(project, options, row_audio))
            else:
                return False
        elif path == '/api/forge-export/plan':
            import forge_export
            project = payload.get('project')
            if not isinstance(project, dict):
                raise ValueError('项目数据格式不正确')

            def audio_path(row):
                audio = row.get('audio') or {}
                if audio.get('takeId'):
                    return str(self.localtts.file(str(audio['takeId'])))
                return str(audio.get('path') or '')

            handler.send_json(forge_export.plan(project, audio_path,
                                                portrait_root=payload.get('portraitRoot') or None,
                                                export_mode=payload.get('exportMode')))
        elif path == '/api/forge-export/open-folder':
            # 导出成功后“打开文件夹”：只在 Windows 桌面上做（os.startfile），
            # Box/Linux 上会直接报“只在 Windows 上支持”，前端改成只显示路径。
            folder = str(payload.get('path') or '')
            if not folder or not Path(folder).is_dir():
                raise ValueError('文件夹不存在：' + folder)
            if os.name != 'nt':
                raise ValueError('打开文件夹只在 Windows 上支持')
            os.startfile(folder)
            handler.send_json({'ok': True})
        elif path == '/api/forge-export/draft':
            from forge_export import build, detect_install
            from forge_draft import draft_root
            project = payload.get('project')
            if not isinstance(project, dict):
                raise ValueError('项目数据格式不正确')
            destination = payload.get('destination')
            if not destination:
                # 不传目标目录时落进剪映草稿库（否则落在进程 cwd，剪映里根本看不到）
                root = draft_root()
                destination = str(root) if root else ''
            options = {'draftDirectory': destination,
                       'name': payload.get('name'),
                       'install': payload.get('install') or detect_install(),
                       'includeSprites': payload.get('includeSprites', True),
                       'includeCards': payload.get('includeCards', True),
                       'includeProps': payload.get('includeProps', True),
                       'includeSfx': payload.get('includeSfx', True),
                       # portraitRoot 只给测试用（Box/工作区没有 F:\Assets 时传替身目录），
                       # 不传就认默认立绘库，PC 行为一点没变。
                       'portraitRoot': payload.get('portraitRoot') or None,
                       # 导出方式：只有明确传 'template' 才走模板模式，
                       # 不传/传别的都走原来的从头建草稿（默认行为不变）
                       'exportMode': 'template' if payload.get('exportMode') == 'template' else ''}

            def audio_path(row):
                audio = row.get('audio') or {}
                if audio.get('takeId'):
                    return str(self.localtts.file(str(audio['takeId'])))
                return str(audio.get('path') or '')

            handler.send_json(build(project, options, audio_path))
        elif path in ('/api/localtts/trash', '/api/localtts/restore'):
            handler.send_json(self.localtts.trash_take(payload.get('id'), path.endswith('restore')))
        elif path == '/api/localtts/start':
            handler.send_json(self.localtts.request_start(payload))
        elif path == '/api/localtts/close':
            self.localtts.close()
            handler.send_json({'ok': True})
        elif path == '/api/localtts/pick':
            handler.send_json({'paths':file_dialog.browse_for_images('选择固定参考音频',file_filter='音频\0*.wav;*.mp3;*.flac;*.ogg;*.m4a\0\0')})
        elif path == '/api/roughcut/subtitle-preset':
            from dialogue_timeline import normalize_dialogue
            from rough_cut import number, atomic_json
            style = normalize_dialogue({'subtitleStyle':payload},None,number)['subtitleStyle']
            atomic_json(self.cut.root/'subtitle-preset.json',style)
            handler.send_json(style)
        elif path == '/api/roughcut/rename-sprite':
            item = self.cut.sprites.metadata(payload.get('id'))
            if item is None:
                raise ValueError('立绘不存在')
            handler.send_json(self.cut.sprites.update(item['id'],False,payload.get('name'),item['note'],item['favorite']))
        elif path == '/api/backgrounds/pick':
            handler.send_json({'paths': file_dialog.browse_for_backgrounds()})
        elif path == '/api/backgrounds/import':
            paths = payload.get('paths')
            folder = payload.get('folder')
            if folder:
                root = Path(str(folder)).resolve()
                if not root.is_dir():
                    raise ValueError('素材文件夹不存在')
                paths = []
                for directory, dirs, files in os.walk(root, followlinks=False):
                    dirs[:] = [d for d in dirs if not (Path(directory)/d).is_symlink()]
                    for name in sorted(files):
                        p = Path(directory) / name
                        if p.suffix.lower() in IMAGE_EXTENSIONS | VIDEO_EXTENSIONS:
                            paths.append(str(p))
                            if len(paths) > 200:
                                raise ValueError('文件夹内超过 200 个素材，请分批选择文件导入')
            if not isinstance(paths, list) or not 1 <= len(paths) <= 200:
                raise ValueError('一次请选择 1–200 个背景文件')
            results = []
            for value in paths:
                try:
                    result = self.backgrounds.import_file(Path(str(value)), payload.get('tags', []))
                    results.append({'source': Path(str(value)).name, **result})
                except (ValueError, OSError, Image.DecompressionBombError) as error:
                    results.append({'source': Path(str(value)).name, 'error': str(error)})
            handler.send_json({'results': results})
        elif path == '/api/backgrounds/update':
            handler.send_json(self.backgrounds.update(payload.get('id'), payload.get('name'),
                                                      payload.get('tags', []), payload.get('favorite')))
        elif path in ('/api/backgrounds/trash', '/api/backgrounds/restore'):
            handler.send_json(self.backgrounds.trash(payload.get('id'), path.endswith('restore')))
        elif path == '/api/roughcut/options':
            handler.send_json(self.cut.save_options(payload))
        elif path == '/api/roughcut/build-script':
            from script_plan import build_timeline
            from rough_cut import number
            handler.send_json(build_timeline(payload,self.cut,number))
        elif path == '/api/roughcut/rebuild-preview':
            from script_rebuild import preview
            handler.send_json(preview(payload,self.cut))
        elif path == '/api/roughcut/save':
            handler.send_json(self.cut.save(payload))
        elif path == '/api/roughcut/export':
            handler.send_json(self.cut.export(payload))
        else:
            return False
        return True

    # ---- 语音合成独立页：复用 localtts.generate 的 takes 存储，不另写生成 ----
    def _standalone_dir(self):
        folder = self.localtts.root / 'standalone'
        folder.mkdir(parents=True, exist_ok=True)
        return folder

    @staticmethod
    def _safe_standalone_name(name):
        cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_', str(name or '')).strip().strip('. ')
        return (cleaned[:80].rstrip('. ') or 'take')

    @staticmethod
    def _wav_duration(path):
        try:
            with wave.open(str(path), 'rb') as stream:
                rate = stream.getframerate()
                return stream.getnframes() / rate if rate else 0.0
        except (wave.Error, EOFError, OSError):
            return 0.0

    def _voice_synth_item(self, path):
        stat = path.stat()
        return {'name': path.name, 'path': str(path),
                'duration': round(self._wav_duration(path), 3), 'size': stat.st_size,
                'url': '/api/voice-synth/media?name=' + quote(path.name),
                'created': datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat()}

    def voice_synth_adopt(self, payload):
        take_id = payload.get('takeId')
        source = self.localtts.file(take_id)  # 32 位 hex + take 存在，复用现成的校验
        name = str(payload.get('name') or '').strip()
        if not name:
            try:
                name = json.loads((self.localtts.records / (str(take_id) + '.json')
                                   ).read_text('utf-8')).get('name') or ''
            except (OSError, ValueError):
                name = ''
        safe = self._safe_standalone_name(name or take_id)
        folder = self._standalone_dir()
        stamp = datetime.now().strftime('%Y%m%d-%H%M%S')
        #音频名称在前,时间戳在后,列表里一眼认得出
        dest = folder / f'{safe}-{stamp}.wav'
        counter = 2
        while dest.exists():
            dest = folder / f'{safe}-{stamp}-{counter}.wav'
            counter += 1
        shutil.copy2(source, dest)
        item = self._voice_synth_item(dest)
        return {'name': item['name'], 'path': item['path'], 'duration': item['duration'],
                'size': item['size'], 'url': item['url']}

    def voice_synth_list(self):
        folder = self._standalone_dir()
        files = [item for item in folder.glob('*.wav') if item.is_file()]
        files.sort(key=lambda item: item.stat().st_mtime, reverse=True)
        return {'items': [self._voice_synth_item(item) for item in files]}

    def _voice_synth_file(self, name):
        # 只认 standalone 目录里的纯 basename：带 ../ 或分隔符的一律拒绝。
        if not name or name != Path(name).name:
            return None
        folder = self._standalone_dir()
        target = (folder / name).resolve()
        if not target.is_relative_to(folder.resolve()) or not target.is_file():
            return None
        return target

    def voice_synth_save(self, payload):
        #WebView2下a[download]静默无效,直接返回本地路径供提示+打开文件夹
        name = str(payload.get('name') or '').strip()
        if name:
            target = self._voice_synth_file(name)
            if target is None:
                raise ValueError('音频文件不存在')
            return {'path': str(target), 'dir': str(target.parent), 'name': target.name}
        take_id = payload.get('takeId')
        source = self.localtts.file(take_id)
        label = str(payload.get('label') or '').strip()
        safe = self._safe_standalone_name(label or take_id)
        folder = self.localtts.root / 'exports'
        folder.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime('%Y%m%d-%H%M%S')
        dest = folder / f'{safe}-{stamp}.wav'
        counter = 2
        while dest.exists():
            dest = folder / f'{safe}-{stamp}-{counter}.wav'
            counter += 1
        shutil.copy2(source, dest)
        return {'path': str(dest), 'dir': str(folder), 'name': dest.name}

    # ---- 字幕对齐独立页：复用 _trimmed_wav + forge-subtitle/analyze 的 jp 分支 ----
    def _subtitle_align_trim_dir(self):
        # 数据目录下新建 SubtitleAlign/trim/（localtts.root 是 <数据目录>/LocalTTS）。
        folder = self.localtts.root.parent / 'SubtitleAlign' / 'trim'
        folder.mkdir(parents=True, exist_ok=True)
        return folder

    def subtitle_align_pick_audio(self, payload):
        # payload.paths 直传（程序化/自动化用）；不传则弹本机文件对话框，
        # 照抄 /api/forge-voice/whole-import 的 browse_for_images 用法。
        paths = payload.get('paths')
        if not isinstance(paths, list) or not paths:
            paths = file_dialog.browse_for_images('选择要对齐的音频',
                                                  file_filter='音频\0*.wav;*.mp3;*.m4a;*.flac;*.ogg\0\0')
        if not paths:
            return {'cancelled': True}
        source = Path(str(paths[0]))
        if not source.is_file():
            raise ValueError('音频文件不存在：' + str(source))
        if source.suffix.lower() not in AUDIO_EXTENSIONS:
            raise ValueError('请选择 wav/mp3/m4a/flac/ogg 音频')
        return {'path': str(source)}

    def _subtitle_align_upload_dir(self):
        folder = self.localtts.root.parent / 'SubtitleAlign' / 'uploads'
        folder.mkdir(parents=True, exist_ok=True)
        return folder

    def _subtitle_align_upload_file(self, name):
        # 只认上传目录里的纯 basename，带路径的一律拒绝。
        if not name or name != Path(name).name:
            return None
        folder = self._subtitle_align_upload_dir()
        target = (folder / name).resolve()
        if not target.is_relative_to(folder.resolve()) or not target.is_file():
            return None
        return target

    def _subtitle_align_upload_item(self, path):
        stat = path.stat()
        return {
            'name': path.name,
            'path': str(path),
            'duration': round(self._wav_duration(path), 3),
            'size': stat.st_size,
            'created': datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat(),
            'url': '/api/subtitle-align/upload-media?name=' + quote(path.name),
            'source': 'upload',
        }

    def subtitle_align_list_uploads(self):
        folder = self._subtitle_align_upload_dir()
        files = [item for item in folder.glob('*.wav') if item.is_file()]
        files.sort(key=lambda item: item.stat().st_mtime, reverse=True)
        return {'items': [self._subtitle_align_upload_item(item) for item in files]}

    def subtitle_align_upload(self, content_type, body):
        """POST /api/subtitle-align/upload：浏览器上传的音频（multipart）。

        统一解成 16kHz 单声道 WAV 再收进 SubtitleAlign/uploads；
        中文识别和跨文字对齐都吃这个路径，不把原文件名当路径用。
        """
        if len(body) > AUDIO_UPLOAD_MAX_BYTES:
            raise ValueError('音频太大，最多 200 MB')
        filename, content = parse_multipart_file(body, content_type)
        original = Path(str(filename or '')).name
        suffix = Path(original).suffix.lower()
        if not original or suffix not in AUDIO_EXTENSIONS:
            raise ValueError('请选择 WAV/MP3/M4A/FLAC/OGG 音频')
        if not content:
            raise ValueError('音频文件是空的')

        import numpy as np
        from subtitle_asr import decode_audio

        folder = self._subtitle_align_upload_dir()
        temporary = folder / f'.upload-{uuid.uuid4().hex}{suffix}'
        temporary.write_bytes(content)
        try:
            samples = decode_audio(str(temporary))
        except Exception as error:
            raise ValueError('音频解码失败，换一段 WAV/MP3/M4A 试试') from error
        finally:
            try:
                temporary.unlink()
            except OSError:
                pass
        if samples.size == 0:
            raise ValueError('音频里没有可识别的声音')

        stamp = datetime.now().strftime('%Y%m%d-%H%M%S')
        safe = self._safe_standalone_name(Path(original).stem or 'audio')
        target = folder / f'{stamp}-{safe}.wav'
        counter = 2
        while target.exists():
            target = folder / f'{stamp}-{safe}-{counter}.wav'
            counter += 1
        pcm = (np.clip(samples, -1.0, 1.0) * 32767.0).astype(np.int16)
        with wave.open(str(target), 'wb') as stream:
            stream.setnchannels(1)
            stream.setsampwidth(2)
            stream.setframerate(16000)
            stream.writeframes(pcm.tobytes())
        return self._subtitle_align_upload_item(target)

    def subtitle_align_analyze(self, payload):
        raw = str(payload.get('path') or '').strip()
        if not raw:
            raise ValueError('请先选择音频')
        source = Path(raw)
        if not source.is_file():
            raise ValueError('音频文件不存在：' + str(source))
        if source.suffix.lower() not in AUDIO_EXTENSIONS:
            raise ValueError('请选择 wav/mp3/m4a/flac/ogg 音频')
        # 修音缓存：文件名 = 源路径 sha1 + 源 mtime（_trimmed_wav 再按 mtime 校验一次）。
        digest = hashlib.sha1(str(source.resolve()).encode('utf-8')).hexdigest()
        cache = self._subtitle_align_trim_dir() / f'{digest}-{int(source.stat().st_mtime)}.wav'
        trimmed, trim_info = self._trimmed_wav(source, cache)
        # 下面一字不差照搬 /api/forge-subtitle/analyze 的 jp 分支，
        # 只是输入换成修过音的 wav，并附上 trim 信息和播放 token。
        # 第 3 阶段（2026-11-22）：给了日文 + 中文，走新管线
        # subtitle_align2.align_subtitles（日文是时间尺子，中文挂上去），
        # 返回 cue 置信度 + SRT 文本 + 耳检清单；没日文时走旧路子，不动。
        from forge_subtitle import analyze
        jp_text = str(payload.get('jpText') or '').strip()
        zh_text = payload.get('text') or ''
        if jp_text and str(zh_text).strip():
            from subtitle_align2 import align_subtitles, split_jp_clauses, split_jp_sentences
            ja_spans = None
            try:
                from subtitle_asr import recognize_ja_clause_times
                jp_clauses = [part for sent in split_jp_sentences(jp_text)
                              for part in split_jp_clauses(sent)]
                ja_spans = recognize_ja_clause_times(
                    str(trimmed), jp_clauses,
                    self.localtts.root.parent / 'SubtitleAlign')
            except Exception:
                ja_spans = None
            res = align_subtitles(
                str(trimmed), jp_text, zh_text,
                token_counts=payload.get('tokenCounts'),
                names=payload.get('names') or None,
                ja_spans=ja_spans)
            result = {
                'cues': [{'start': c['start'], 'end': c['end'],
                          'text': c['text'], 'conf': c['conf'],
                          'semantic': c.get('semantic', 'unverified')}
                         for c in res['cues']],
                'duration': res['total'],
                'timingSource': res['timing_source'],
                'srt': res['srt'],
                'violations': res['violations'],
                'earCheck': res['ear_check'],
                'mfaInfo': res['mfa_info'],
                'trim': trim_info,
            }
        elif jp_text:
            from forge_bilingual import align_cues
            jp_cues = analyze(str(trimmed), jp_text)
            aligned = align_cues(jp_cues['cues'], jp_text, zh_text)
            aligned['duration'] = jp_cues.get('duration')
            aligned['segments'] = jp_cues.get('segments')
            aligned['jpCues'] = jp_cues.get('cues')
            aligned['segmentSpans'] = jp_cues.get('segmentSpans')
            aligned['finePauses'] = jp_cues.get('finePauses')
            aligned['trim'] = trim_info
            result = aligned
        else:
            result = analyze(str(trimmed), zh_text)
            result['trim'] = trim_info
        token = uuid.uuid4().hex
        if len(self.subtitle_align_media) >= 16:
            self.subtitle_align_media.pop(next(iter(self.subtitle_align_media)))
        self.subtitle_align_media[token] = {'path': str(trimmed)}
        result['mediaUrl'] = '/api/subtitle-align/media?token=' + token
        return result

    def subtitle_align_export_srt(self, payload):
        #WebView2下Blob下载静默无效,直接写入SubtitleAlign/exports并返回路径供一键打开
        content = str(payload.get('content') or '')
        if not content.strip():
            raise ValueError('没有可导出的字幕内容')
        raw_name = str(payload.get('name') or '字幕识别').strip()
        if raw_name.lower().endswith('.srt'):
            raw_name = raw_name[:-4]
        safe = self._safe_standalone_name(raw_name or '字幕识别')
        folder = self.localtts.root.parent / 'SubtitleAlign' / 'exports'
        folder.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime('%Y%m%d-%H%M%S')
        dest = folder / f'{safe}-{stamp}.srt'
        counter = 2
        while dest.exists():
            dest = folder / f'{safe}-{stamp}-{counter}.srt'
            counter += 1
        dest.write_text(content, encoding='utf-8')
        return {'path': str(dest), 'dir': str(folder), 'name': dest.name}

    def subtitle_align_recognize(self, payload):
        """字幕识别：本地中文 ASR。

        有原稿时用 ASR 字级时间戳给原稿打轴（ASR 锚定）；没有原稿时直接
        返回识别草稿。识别结果只做草稿，前端仍允许逐条改字/改时间/导出。
        """
        raw = str(payload.get('path') or '').strip()
        if not raw:
            raise ValueError('请先选择音频')
        source = Path(raw)
        if not source.is_file():
            raise ValueError('音频文件不存在：' + str(source))
        if source.suffix.lower() not in AUDIO_EXTENSIONS:
            raise ValueError('请选择 wav/mp3/m4a/flac/ogg 音频')
        digest = hashlib.sha1(str(source.resolve()).encode('utf-8')).hexdigest()
        cache = self._subtitle_align_trim_dir() / f'{digest}-{int(source.stat().st_mtime)}.wav'
        trimmed, trim_info = self._trimmed_wav(source, cache)
        from subtitle_asr import ASRError, align_known_text, recognize
        data = recognize(
            str(trimmed),
            self.localtts.root.parent / 'SubtitleAlign',
            device=str(payload.get('device') or 'auto'),
            compute_type=str(payload.get('computeType') or ''),
            model_path=str(payload.get('modelPath') or ''),
        )
        text = str(payload.get('text') or '')
        timing = 'ASR'
        warning = ''
        match = None
        issues = []
        if text.strip():
            try:
                aligned = align_known_text(text, data['cues'], data['duration'])
                cues = aligned['cues']
                timing = 'ASR-ALIGN'
                match = aligned['match']
                issues = aligned['issues']
            except ASRError as exc:
                # 原稿和识别差太多：不要硬贴，先把识别草稿交出来让用户核对。
                warning = str(exc)
                cues = data['cues']
                text = data['text']
            except Exception as exc:
                warning = '原稿对齐失败：' + str(exc)
                cues = data['cues']
                text = data['text']
        else:
            cues = data['cues']
            text = data['text']
        token = uuid.uuid4().hex
        if len(self.subtitle_align_media) >= 16:
            self.subtitle_align_media.pop(next(iter(self.subtitle_align_media)))
        self.subtitle_align_media[token] = {'path': str(trimmed)}
        return {
            'cues': cues,
            'text': text,
            'duration': data['duration'],
            'timingSource': timing,
            'match': match,
            'violations': issues,
            'warning': warning,
            'model': data['model'],
            'device': data['device'],
            'computeType': data['computeType'],
            'trim': trim_info,
            'mediaUrl': '/api/subtitle-align/media?token=' + token,
        }

    def publish_draft(self,payload,result):
        result=self.draft_publisher.publish(payload,result)
        if result.get('published'):
            self.cut.save_options(dict(draftDirectory=str(Path(result['path']).parent)))
        return result

    def _trimmed_wav(self, source, cache_path):
        """把一段音频修音（去 leading filler + 尾部静音），写进缓存。

        返回 (修过音的 wav 路径, {headTrimMs, trimmedMs, fullMs})。
        修音信息放缓存同名的 .trim.json：源音频变了（mtime 更新）或信息丢了才重修。
        修不了（读不到/整段静音）时回落到原音频，head 记 0，
        不让一行修不了就让整页挂掉——和 _trim_voice_wav 自己的回落约定一致。
        """
        import json
        from forge_export import _trim_voice_wav
        source = Path(source)
        cache_path = Path(cache_path)
        info_path = cache_path.with_suffix('.trim.json')
        if cache_path.is_file() and info_path.is_file() and cache_path.stat().st_mtime >= source.stat().st_mtime:
            try:
                info = json.loads(info_path.read_text('utf-8'))
                return cache_path, {'headTrimMs': int(info['headTrimMs']),
                                    'trimmedMs': int(info['trimmedMs']), 'fullMs': int(info['fullMs'])}
            except (OSError, ValueError, KeyError, TypeError):
                pass
        head, trimmed, full = _trim_voice_wav(source, cache_path)
        if head is None:
            return source, {'headTrimMs': 0, 'trimmedMs': round(full * 1000), 'fullMs': round(full * 1000)}
        info = {'headTrimMs': round(head * 1000), 'trimmedMs': round(trimmed * 1000),
                'fullMs': round(full * 1000)}
        info_path.write_text(json.dumps(info), 'utf-8')
        return cache_path, info

    def _trim_dir(self, project_id):
        cache_dir = self.forge_project.root / str(project_id) / 'trim'
        cache_dir.mkdir(parents=True, exist_ok=True)
        return cache_dir

    def _trimmed_row_wav(self, project_id, row_id):
        """某一行的配音修音版（缓存 Projects/<项目 id>/trim/<行 id>.wav）。"""
        return self._trimmed_wav(self.row_audio(project_id, row_id),
                                 self._trim_dir(project_id) / (str(row_id) + '.wav'))

    def _trimmed_whole_wav(self, project_id):
        """整段配音（口播）的修音版（缓存 Projects/<项目 id>/trim/whole.wav）。"""
        project = self.forge_project.load(project_id)
        whole = (project.get('voice') or {}).get('whole') or {}
        target = Path(str(whole.get('wav') or '').strip())
        if not target.is_file():
            raise ValueError('整段音频不存在')
        return self._trimmed_wav(target, self._trim_dir(project_id) / 'whole.wav')

    def row_audio(self, project_id, row_id):
        """按「项目 id + 行 id」定位这一行的配音文件。

        故意不让前端传路径：接口只认项目里已经存下的音频，
        免得变成任意文件读取器。
        """
        if not project_id or not row_id:
            raise ValueError('缺少 project 或 row 参数')
        project = self.forge_project.load(project_id)
        rows = ((project.get('script') or {}).get('rows') or [])
        row = next((item for item in rows if str(item.get('id')) == str(row_id)), None)
        if row is None:
            raise ValueError('这一行不在项目里')
        audio = row.get('audio') if isinstance(row.get('audio'), dict) else {}
        take = str(audio.get('takeId') or '').strip()
        if not take:
            # M3 配音页只往 voice.lines 里写 take（行上不挂 audio），这里也要认，
            # 不然所有 M3 生成的行都定位不到音频，字幕页根本开不了工。
            line = ((project.get('voice') or {}).get('lines') or {}).get(str(row_id)) or {}
            take = str(line.get('takeId') or line.get('wav') or '').strip()
        if take:
            target = Path(self.localtts.file(take))
        else:
            target = Path(str(audio.get('path') or '').strip())
        if not target.is_file():
            raise ValueError('配音文件不存在：' + (target.name or '（这一行还没配音）'))
        return target

    def get(self, handler, path, query):
        arg = lambda name, default='': query.get(name, [default])[0]
        if path == '/api/douyin-emoji/status':
            handler.send_json(self.douyin_emoji.status())
        elif path == '/api/picker/status':
            # 更多功能页的卡片问一句取用精灵打不打得开，只查不启动。
            from picker_runtime import companion_status
            ready, detail = companion_status()
            handler.send_json({'ok': True, 'available': ready, 'detail': detail})
        elif path == '/api/douyin-emoji/image':
            data = self.douyin_emoji.image(arg('url'))
            handler.send_bytes(data, self.douyin_emoji.image_type(data))
        elif path == '/api/emoji-story/list':
            handler.send_json(self.emoji_story.scan(
                offset=arg('offset') or 0,
                limit=arg('limit') or None,
                search=arg('search') or '',
                category=arg('category') or 'all',
                favorite=str(arg('favorite') or '').lower() in ('1', 'true', 'yes'),
                refresh=str(arg('refresh') or '').lower() in ('1', 'true', 'yes'),
                ids=query.get('ids', []),
            ))
        elif path == '/api/emoji-story/thumb':
            stream_file(handler, self.emoji_story.thumb(arg('id'), arg('size') or 160))
        elif path == '/api/emoji-story/image':
            stream_file(handler, self.emoji_story.image(arg('id')))
        elif path == '/api/emoji-story/audio':
            stream_file(handler, self.emoji_story.audio_path(arg('id')))
        elif path == '/api/update/status':
            handler.send_json(self.update_feedback.status())
        elif path == '/api/update/download/status':
            handler.send_json(self.update_feedback.downloader.status())
        elif path.startswith('/api/forge-project/'):
            action = {'list': self.forge_project.list,
                      'last': self.forge_project.last,
                      'load': lambda: self.forge_project.load(arg('id'))}.get(path.rsplit('/', 1)[-1])
            if action is None:
                return False
            handler.send_json(action())
        elif path == '/api/forge-export/options':
            from forge_export import default_directory, detect_install
            handler.send_json({'draftDirectory': default_directory(), 'install': detect_install()})
        elif path == '/api/forge-export/dir-check':
            # 输入框里的路径是上回别的机器上存的，导出前先问一句在不在。
            from forge_export import default_directory
            typed = str(arg('path') or '').strip()
            target = Path(typed) if typed else None
            fallback = default_directory()
            handler.send_json({
                'typed': typed,
                'exists': bool(target and target.is_dir()),
                'defaultDirectory': fallback,
                'defaultExists': bool(fallback and Path(fallback).is_dir()),
            })
        elif path == '/api/forge-draft/overview':
            import forge_draft
            # 剪映可能刚装好/刚升级，缓存的安装目录要能作废
            if arg('refresh'):
                forge_draft.forget_install()
            handler.send_json(forge_draft.overview())
        elif path == '/api/forge-media/row-audio':
            # trimmed=1 时放修过音的版本（去 filler + 尾静音），字幕页试听用它，
            # 播放头才能对上字幕时间；默认放原 take，老调用方不变。
            if arg('trimmed') in ('1', 'true'):
                stream_file(handler, self._trimmed_row_wav(arg('project'), arg('row'))[0])
            else:
                stream_file(handler, self.row_audio(arg('project'), arg('row')))
        elif path == '/api/forge-voice/whole-media':
            # 整段配音试听：只放项目 voice.whole 里已经存下的那条音频，
            # 和 row-audio 一样的信任模型（项目文件是用户自己的数据）。
            if arg('trimmed') in ('1', 'true'):
                stream_file(handler, self._trimmed_whole_wav(arg('project'))[0])
                return
            project = self.forge_project.load(arg('project'))
            whole = (project.get('voice') or {}).get('whole') or {}
            target = Path(str(whole.get('wav') or '').strip())
            if not target.is_file():
                raise ValueError('整段音频不存在')
            stream_file(handler, target)
        elif path == '/api/forge-subtitle/peaks':
            audio = str(arg('path') or '').strip()
            if not audio and arg('takeId'):
                audio = str(self.localtts.file(arg('takeId')))
            if not audio and arg('project') and arg('row'):
                if arg('trimmed') in ('1', 'true'):
                    audio = str(self._trimmed_row_wav(arg('project'), arg('row'))[0])
                else:
                    audio = str(self.row_audio(arg('project'), arg('row')))
            if not audio and arg('project') and arg('whole') in ('1', 'true'):
                if arg('trimmed') in ('1', 'true'):
                    audio = str(self._trimmed_whole_wav(arg('project'))[0])
                else:
                    project = self.forge_project.load(arg('project'))
                    whole = (project.get('voice') or {}).get('whole') or {}
                    audio = str(whole.get('wav') or '')
            from forge_subtitle import peaks
            handler.send_json(peaks(audio, arg('buckets') or 0))
        elif path == '/api/voice-synth/list':
            handler.send_json(self.voice_synth_list())
        elif path == '/api/voice-synth/media':
            target = self._voice_synth_file(arg('name'))
            if target is None:
                handler.send_error(404)
                return True
            stream_file(handler, target)
        elif path == '/api/subtitle-align/media':
            entry = self.subtitle_align_media.get(arg('token'))
            if not entry:
                handler.send_error(404)
                return True
            target = Path(entry['path'])
            if not target.is_file():
                handler.send_error(404)
                return True
            stream_file(handler, target)
        elif path == '/api/subtitle-align/uploads':
            handler.send_json(self.subtitle_align_list_uploads())
        elif path == '/api/subtitle-align/upload-media':
            target = self._subtitle_align_upload_file(arg('name'))
            if target is None:
                handler.send_error(404)
                return True
            stream_file(handler, target)
        elif path == '/api/forge-assets/list':
            from forge_assets import list_assets
            handler.send_json(list_assets(arg('kind'), arg('root') or None))
        elif path == '/api/forge-assets/media':
            from forge_assets import resolve_media
            stream_file(handler, resolve_media(arg('path'), arg('root') or None))
        elif path == '/api/forge-cast/file':
            # 预览要按绝对路径取立绘；只允许立绘库目录里的文件。
            # root 只给测试用（Box / 工作区没有 F:\Assets 时传替身目录），不传就认默认库。
            import forge_cast
            target = Path(str(arg('path') or '')).resolve()
            if not str(target).lower().endswith('.png') or not target.is_file():
                handler.send_error(404)
                return True
            allowed = Path(str(arg('root'))).resolve() if arg('root') else forge_cast.default_root().resolve()
            if not target.is_relative_to(allowed):
                handler.send_error(403)
                return True
            stream_file(handler, target)
        elif path == '/api/forge-cast/works':
            from forge_cast import works
            handler.send_json(works(arg('root') or None))
        elif path == '/api/forge-cast/expressions':
            import asset_archive
            from forge_cast import archive_key, expressions
            work, role = arg('work'), arg('role')
            data = expressions(work, role, arg('root') or None)
            # 收藏按文件名记（表情名是人工改的，会变），前端拿 files 里的名字对回来
            table = asset_archive.cards('sprite')
            cards = {}
            for faces in (data.get('files') or {}).values():
                for filename in faces.values():
                    card = table.get(archive_key(work, role, filename))
                    if isinstance(card, dict):
                        cards[filename] = {'favorite': bool(card.get('favorite')),
                                           'tags': list(card.get('tags') or [])}
            data['cards'] = cards
            handler.send_json(data)
        elif path == '/api/forge-cast/resolve':
            from forge_cast import resolve
            handler.send_json(resolve(arg('work'), arg('role'), arg('group'), arg('expression'),
                                      arg('root') or None))
        elif path == '/api/forge-cast/media':
            from forge_cast import resolve
            item = resolve(arg('work'), arg('role'), arg('group'), arg('expression'), arg('root') or None)
            file = Path(item['path'])
            if not file.is_file():
                handler.send_error(404)
                return True
            stream_file(handler, file)
        elif path == '/api/assistant/settings':
            handler.send_json(self.assistant.settings())
        elif path == '/api/assistant/job':
            handler.send_json(self.assistant.job(arg('id')))
        elif path == '/api/composition':
            handler.send_json(self.composition.list())
        elif path == '/api/timeline-voice/jobs':
            handler.send_json(self.timelinevoicejobs.list())
        elif path == '/api/timeline-voice/job':
            handler.send_json(self.timelinevoicejobs.job(arg('id')))
        elif path == '/api/timeline-voice/history':
            handler.send_json(self.timelinevoice.history(arg('target')))
        elif path == '/api/audio':
            handler.send_json(self.audio.list(arg('search'),arg('kind'),arg('trash')=='1'))
        elif path == '/api/audio/media':
            stream_file(handler,self.audio.file(arg('id')))
        elif path == '/api/script/presets':
            handler.send_json(self.scriptvoice.presets())
        elif path == '/api/script/drafts':
            handler.send_json(self.scriptvoice.list_plans())
        elif path == '/api/script/draft':
            handler.send_json(self.scriptvoice.plan(arg('id')))
        elif path == '/api/script/jobs':
            handler.send_json(self.scriptvoice.list())
        elif path == '/api/script/job':
            handler.send_json(self.scriptvoice.job(arg('id')))
        elif path == '/api/localtts/component':
            handler.send_json(self.localtts.component_status())
        elif path == '/api/localtts/settings':
            handler.send_json(self.localtts.settings())
        elif path == '/api/localtts/hardware':
            from tts_device import probe
            handler.send_json(probe())
        elif path == '/api/localtts/devices':
            handler.send_json(self.localtts.devices())
        elif path == '/api/localtts/voices':
            handler.send_json(self.localtts.voices.scan())
        elif path == '/api/localtts/models':
            handler.send_json(self.localtts.models(arg('root') or None))
        elif path == '/api/localtts/history':
            handler.send_json(self.localtts.history(arg('trash')=='1'))
        elif path == '/api/localtts/media':
            stream_file(handler,self.localtts.file(arg('id')))
        elif path == '/api/roughcut/subtitle-preset':
            from dialogue_timeline import DEFAULT_STYLE
            import json
            preset = self.cut.root/'subtitle-preset.json'
            handler.send_json(json.loads(preset.read_text('utf-8')) if preset.is_file() else DEFAULT_STYLE)
        elif path == '/api/backgrounds':
            handler.send_json(self.backgrounds.list(arg('search'), arg('kind'), arg('favorite')=='1', arg('trash')=='1'))
        elif path in ('/api/backgrounds/media', '/api/backgrounds/thumb'):
            item_id = arg('id')
            item = self.backgrounds.get(item_id, arg('trash')=='1')
            file = self.backgrounds.media / item['filename']
            if path.endswith('thumb'):
                file = self.backgrounds.thumbs / (item['id'] + '.jpg')
            if not file.is_file():
                handler.send_error(404)
                return True
            stream_file(handler, file)
        elif path == '/api/roughcut/options':
            handler.send_json(self.cut.options())
        elif path == '/api/roughcut/projects':
            handler.send_json(self.cut.list_projects())
        elif path == '/api/roughcut/project':
            handler.send_json(self.cut.load(arg('id')))
        elif path == '/api/roughcut/sprites':
            #Ordinary sprites only; the existing special partition stays separate.
            offset = max(0, int(arg('offset', '0')))
            handler.send_json(self.cut.sprites.list(False, search=arg('search'), limit=48, offset=offset))
        elif path == '/api/roughcut/sprite':
            file = self.cut.sprites.file(arg('id'), False)
            if not file:
                handler.send_error(404)
                return True
            with Image.open(file) as image:
                image = image.convert('RGBA')
                if arg('alignment'):
                    import json
                    from composition_library import render_aligned
                    image=render_aligned(file,json.loads(arg('alignment')))
                else:
                    box = image.getchannel('A').getbbox()
                    if box:image = image.crop(box)
                buffer = io.BytesIO()
                image.save(buffer, 'PNG')
            handler.send_bytes(buffer.getvalue(), 'image/png', cache_seconds=600)
        else:
            return False
        return True


def stream_file(handler, path):
    """Single-byte-range streaming keeps large video previews out of RAM."""
    size = path.stat().st_size
    start, end = 0, size-1
    range_header = handler.headers.get('Range', '')
    if range_header:
        match = re.fullmatch(r'bytes=(\d*)-(\d*)', range_header)
        try:
            if not match or not any(match.groups()):
                raise ValueError()
            left, right = match.groups()
            if left:
                start = int(left)
                end = min(size-1, int(right)) if right else size-1
            else:
                suffix = int(right)
                if suffix <= 0:
                    raise ValueError()
                start = max(0, size-suffix)
            if start > end or start >= size:
                raise ValueError()
        except ValueError:
            handler.send_response(416)
            handler.send_header('Content-Range', f'bytes */{size}')
            handler.send_header('Content-Length', '0')
            handler.end_headers()
            return
    handler.send_response(206 if range_header else 200)
    handler.send_header('Content-Type', mimetypes.guess_type(path.name)[0] or 'application/octet-stream')
    handler.send_header('Accept-Ranges', 'bytes')
    handler.send_header('Content-Length', str(end-start+1))
    handler.send_header('Cache-Control', 'no-store')
    if range_header:
        handler.send_header('Content-Range', f'bytes {start}-{end}/{size}')
    handler.end_headers()
    with path.open('rb') as stream:
        stream.seek(start)
        remaining = end-start+1
        while remaining > 0:
            data = stream.read(min(65536, remaining))
            if not data:
                break
            handler.wfile.write(data)
            remaining -= len(data)
