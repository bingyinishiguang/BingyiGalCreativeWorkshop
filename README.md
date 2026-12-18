# 冰翼Gal创作工坊

把Galgame立绘、表情包、配音和台词整理成可直接导入剪映的多轨草稿。Windows桌面本地工具，当前版本v1.0.1。

## 主要功能

- **导出草稿**：粘贴文案按句拆段，支持表情包讲故事等模板，逐段配图配音并导出剪映草稿。
- **立绘合成**：按作品、角色、姿势和表情实时预览，支持单张PNG直写导出，以及勾选自动同步队列的批量合成。
- **素材库**：统一管理立绘、背景、表情包、BGM和音效，支持分类筛选、关键词搜索与收藏。
- **更多功能**：提供按句语音合成、本地字幕识别导出SRT、抖音表情包下载，以及冰翼取用精灵入口。

## 界面预览

导出草稿工作台：

![导出草稿](docs/screenshots/export.png)

立绘合成（单张预览与批量勾选自动队列）：

![立绘合成](docs/screenshots/sprite.png)

![立绘批量合成](docs/screenshots/sprite-batch.png)

素材库管理：

![素材库](docs/screenshots/assets.png)

更多功能：

![更多功能](docs/screenshots/more.png)

## 安装与使用

- 适用系统：Windows 10/11 64位。
- 从Releases下载安装包（如`BingyiGalCreativeWorkshop-Setup-1.0.1.exe`）双击安装即可。本机已装过旧版本时，安装程序会自动检测运行状态并提示先卸载旧版，同时保留原有素材库、设置与AI密钥。
- 安装包和公开仓库均不包含任何游戏版权素材、音色包或模型密钥，需要自备素材或在素材库中导入素材包。
- 安装版用户数据默认保存在`%APPDATA%\BingyiGalCreativeWorkshop`，源码运行版保存在`backend/工作数据`。

## 源码运行与文档

前端（`frontend`目录）：

```powershell
cd frontend
npm install
npm run dev
npm test
npm run build
```

后端（`backend`目录，需Python 3.11及以上）：

```powershell
cd backend
.\.venv\Scripts\python.exe sprite_composer.py
```

详细文档：

- [开发日记](docs/开发日记.md)
- [运维日记](docs/运维日记.md)
- [项目档案](docs/项目档案.md)

## 开源协议

本项目采用[Apache-2.0](LICENSE)协议开源，第三方组件声明见[THIRD_PARTY_NOTICES.md](backend/THIRD_PARTY_NOTICES.md)。
