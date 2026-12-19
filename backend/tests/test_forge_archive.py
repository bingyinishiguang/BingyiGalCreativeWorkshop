"""立绘档案：人工命名压过文件名里的大模型标签，而且能跨项目复用。"""
import json
import shutil
from pathlib import Path

import pytest

from forge_cast import (apply_archive, expressions, label, load_archive, rename_portrait,
                        resolve, save_archive)


def make_library(tmp_path):
    folder = tmp_path / 'lib' / '作品' / '角色'
    folder.mkdir(parents=True)
    for name in ('角色_姿势A_衣服_表情01.png', '角色_姿势A_衣服_表情02.png',
                 '角色_姿势B_衣服_表情01.png'):
        (folder / name).write_bytes(b'png')
    return folder


def test_label_overrides_model_name(tmp_path):
    folder = make_library(tmp_path)
    archive = tmp_path / '档案.json'
    before = expressions('作品', '角色', tmp_path / 'lib', archive)
    assert '表情01' in before['expressions']

    label('作品', '角色', '角色_姿势A_衣服_表情01.png', '惊讶', root=archive, library=tmp_path / 'lib')
    after = expressions('作品', '角色', tmp_path / 'lib', archive)
    assert '惊讶' in after['expressions']
    assert '表情01' not in after['grid']['姿势A_衣服']

    hit = resolve('作品', '角色', '姿势A_衣服', '惊讶', tmp_path / 'lib', archive)
    assert hit['name'] == '角色_姿势A_衣服_表情01.png'
    # 其它组不受影响
    assert '表情01' in after['grid']['姿势B_衣服']


def test_archive_persists_and_is_reusable(tmp_path):
    make_library(tmp_path)
    archive = tmp_path / '档案.json'
    label('作品', '角色', '角色_姿势A_衣服_表情02.png', '害羞', note='看过了，是害羞', root=archive,
          library=tmp_path / 'lib')
    data = load_archive(archive)
    entry = data['作品/角色/角色_姿势A_衣服_表情02.png']
    assert entry['expression'] == '害羞' and '看过了' in entry['note']

    # 换一个"项目"（重新扫描）照样生效
    again = expressions('作品', '角色', tmp_path / 'lib', archive)
    assert '害羞' in again['expressions']


def test_label_rejects_bad_input(tmp_path):
    make_library(tmp_path)
    archive = tmp_path / '档案.json'
    with pytest.raises(ValueError):
        label('作品', '角色', '角色_姿势A_衣服_表情01.png', '', root=archive, library=tmp_path / 'lib')
    with pytest.raises(ValueError):
        label('作品', '角色', '不存在.png', '惊讶', root=archive, library=tmp_path / 'lib')


def test_rename_moves_archive_entry(tmp_path):
    folder = make_library(tmp_path)
    archive = tmp_path / '档案.json'
    label('作品', '角色', '角色_姿势A_衣服_表情01.png', '惊讶', root=archive, library=tmp_path / 'lib')
    result = rename_portrait(folder / '角色_姿势A_衣服_表情01.png', '感动', tmp_path / 'lib', archive)
    assert result['renamed'] is True
    # 档案跟着搬到新文件名，不留指向旧文件的死条目
    data = load_archive(archive)
    assert '作品/角色/角色_姿势A_衣服_感动.png' in data
    assert '作品/角色/角色_姿势A_衣服_表情01.png' not in data


def test_apply_archive_ignores_other_characters(tmp_path):
    groups = {'组': {}}
    folder = tmp_path / 'x'
    folder.mkdir(exist_ok=True)
    path = folder / '角色_组_表情01.png'
    path.write_bytes(b'png')
    groups['组']['表情01'] = path
    archive = {'作品/另一个角色/角色_组_表情01.png': {'expression': '惊讶'}}
    apply_archive(groups, '作品', '角色', archive)
    assert '表情01' in groups['组']
