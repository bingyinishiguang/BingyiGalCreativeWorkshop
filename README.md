# 冰翼Gal创作工坊

我自己写来剪Galgame解说用的Windows本地工具，把立绘、表情包、配音和台词直接整理成能导入剪映的多轨草稿。完全免费，代码全部开源，当前版本v1.1.0。

官网：[小翼抽屉](https://xiaoyispace.top/bgcw/)

## 主要功能

- **导出草稿**：故事按句切段，配好图片和配音后直接写进剪映草稿目录。
- **立绘合成**：按作品、角色、姿势和表情实时预览；单张PNG直接落盘，批量勾选自动进队列。
- **素材库**：集中管理立绘、背景、表情包、BGM和音效，支持筛选、搜索和收藏。
- **更多功能**：按句配音、本地字幕识别导SRT、扫码下载抖音收藏表情、桌面取用精灵。

## 界面截图

导出草稿工作台：

![导出草稿](docs/screenshots/export.png)

立绘单张与批量合成：

![立绘合成](docs/screenshots/sprite.png)

![立绘批量合成](docs/screenshots/sprite-batch.png)

素材库管理：

![素材库](docs/screenshots/assets.png)

更多功能：

![更多功能](docs/screenshots/more.png)

## 安装与使用

- 仅支持Windows 10/11 64位。
- 从[Releases](https://github.com/bingyinishiguang/BingyiGalCreativeWorkshop/releases)下载`BingyiGalCreativeWorkshop-Setup-1.1.0.exe`直接安装。覆盖旧版时会自动提示关闭运行中程序、静默卸载旧版并保留原有素材库和设置。
- 未购商业代码签名，首次运行若被SmartScreen拦截，点“更多信息 → 仍要运行”。
- 安装包和源码仓库均不含游戏版权素材、音色包或AI密钥，需自备并导入素材包。
- 安装版数据默认存在`%APPDATA%\BingyiGalCreativeWorkshop`，源码版存在`backend/工作数据`。

## 源码运行

前端（`frontend`）：

```powershell
cd frontend
npm install
npm run dev
npm test
npm run build
```

后端（`backend`，需Python 3.11及以上）：

```powershell
cd backend
.\.venv\Scripts\python.exe sprite_composer.py
```

文档：[开发日记](docs/开发日记.md) · [运维日记](docs/运维日记.md)

## 开源协议

[Apache-2.0](LICENSE) · 第三方组件见[THIRD_PARTY_NOTICES.md](backend/THIRD_PARTY_NOTICES.md)
