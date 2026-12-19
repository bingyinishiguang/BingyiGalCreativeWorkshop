<!-- 素材库（R2 G2，方案 B 二期改写）：顶栏 3 处入口 + 立绘合成空态「进素材库」都落到这里。
     浏览（默认）：5 个 tab：立绘 / 背景 / 表情包 / BGM / 音效。只做浏览 + 预览，不做“选进项目”。
     一个库（用户验收线）：立绘 / 背景 tab 都读立绘库（GET /api/library，SQLite 索引），
     自有行和链接行同一张表、一个搜索、一个收藏；BGM / 音效还走 forge-assets
     （音频进不了只认图片的立绘库，二期没动它），搜索是本地过滤。
     表情包 tab 和导出页共用一个表情包库（/api/emoji-story），能换库、收藏、去讲故事。
     发现（forge 目录当发现源）：浏览顶栏「发现新素材」调 POST /api/library/discover，
     把目录里还没进库的图片按作品/角色分组，勾上调 POST /api/library/link-import
     链接进库——文件不搬家，库里只记路径。素材包不在发现范围里。
     失联：链接行原文件挪走/删了会显示“源文件找不到了”，预览里「重新定位」
     （POST /api/library/relocate）挑新位置，或「删行」（移入回收站）。
     /api/backgrounds 与 /api/audio 是旧版另一套实现（带收藏夹/回收站），
     本页不用，别两套混用。
     测试用的替身根目录（Box / 工作区）：URL 带 ?assetsRoot= 时才有，PC 上是空的。
     管理（R34，点顶栏「管理」进）：同一个立绘库（/api/library）的全部 / 收藏 /
     回收站 / 素材包视图；「链接导入」和浏览的发现共用 link-import。
     管理接口见 src/api/library.js：GET /api/library（列表）、POST /api/library/update
     （标签/收藏/改名/备注）、trash / restore / delete（回收站）、reveal（文件夹中显示，
     仅 Windows）、import-pick + import-commit（图片导入）、link-import（链接导入）、
     discover（发现）、relocate（失联重新定位）、/api/packs（素材包预览/导入/
     删除/移除链接）、/api/rescan（清缓存并重启程序，调用前先提示）。
     批量操作是逐项调 update/trash/restore/delete：/api/library/batch-save 是批量入库
     新合成的立绘（要 game/character/body/face 进目录），不是批量改元数据，别拿它做批量。 -->
<template>
  <div class="assets-pane">
    <div class="toolbar">
      <div v-if="manageMode" class="manage-banner">
        <n-button size="small" secondary class="manage-toggle" @click="toggleManageMode">
          <template #icon><AppIcon name="chevron-left" /></template>返回浏览
        </n-button>
        <n-tag size="small" type="info" round>素材管理</n-tag>
        <span class="manage-banner-hint">管理立绘库、回收站与素材包</span>
      </div>
      <div class="toolbar-main">
      <n-tabs v-if="!manageMode" class="tabs" :value="tab" @update:value="switchTab">
        <n-tab v-for="t in ASSET_TABS" :key="t.id" :name="t.id">
          {{ t.label }}<span v-if="tabCount(t.id) !== null" class="tab-count">{{ tabCount(t.id) }}</span>
        </n-tab>
      </n-tabs>
      <n-tabs v-else class="tabs" aria-label="管理视图" :value="manageView" @update:value="switchManageView">
        <n-tab v-for="v in MANAGE_VIEWS" :key="v.id" :name="v.id">
          {{ v.label }}<span v-if="manageViewCount(v.id) !== null" class="tab-count">{{ manageViewCount(v.id) }}</span>
        </n-tab>
      </n-tabs>
      <n-button v-if="!manageMode" size="small" secondary class="manage-toggle" @click="toggleManageMode">
        管理
      </n-button>
      </div>
      <div class="filter-row">
      <div v-if="!manageMode && tab === 'sprite'" class="filters">
      <div v-if="works.length" class="filter-field">
        <label class="field-label" for="work-select">作品</label>
        <n-select
          id="work-select"
          class="filter-select"
          aria-label="选择作品"
          :value="selectedWork"
          :options="works.map((w) => ({ label: w, value: w }))"
          @update:value="selectBrowseWork"
        />
      </div>
      <div v-if="roles.length" class="filter-field">
        <label class="field-label" for="role-select">角色</label>
        <n-select
          id="role-select"
          class="filter-select"
          aria-label="选择角色"
          :value="selectedRole"
          :options="roles.map((r) => ({ label: r, value: r }))"
          @update:value="selectBrowseRole"
        />
      </div>
      </div>
      <div v-if="!manageMode && isLibraryTab" class="browse-tools">
        <n-button
          size="small"
          :type="browseFavoriteOnly ? 'primary' : 'default'"
          :class="{ active: browseFavoriteOnly }"
          :aria-pressed="browseFavoriteOnly"
          @click="toggleBrowseFavoriteOnly"
        >
          <template #icon><AppIcon :name="browseFavoriteOnly ? 'star-filled' : 'star'" /></template>只看收藏
        </n-button>
        <n-button size="small" secondary :disabled="discoverLoading" @click="openDiscover">
          {{ discoverLoading ? '正在发现…' : '发现新素材' }}
        </n-button>
      </div>
      <div v-if="!manageMode && (tab === 'bgm' || tab === 'sfx')" class="browse-tools">
        <n-button
          size="small"
          :type="audioFavoriteOnly ? 'primary' : 'default'"
          :class="{ active: audioFavoriteOnly }"
          :aria-pressed="audioFavoriteOnly"
          @click="audioFavoriteOnly = !audioFavoriteOnly"
        >
          <template #icon><AppIcon :name="audioFavoriteOnly ? 'star-filled' : 'star'" /></template>只看收藏
        </n-button>
        <n-button size="small" secondary :disabled="!filteredAudio.length" @click="selectAllAudio">
          全选这些
        </n-button>
      </div>
      <div v-if="!manageMode && tab === 'emoji'" class="browse-tools">
        <n-button
          size="small"
          :type="emojiFavoriteOnly ? 'primary' : 'default'"
          :class="{ active: emojiFavoriteOnly }"
          :aria-pressed="emojiFavoriteOnly"
          @click="toggleEmojiFavoriteOnly"
        >
          <template #icon><AppIcon :name="emojiFavoriteOnly ? 'star-filled' : 'star'" /></template>只看收藏
        </n-button>
        <n-button size="small" secondary :disabled="emojiLoading" @click="loadEmojiAssets({ refresh: true })">
          {{ emojiLoading ? '正在读取…' : '刷新表情包' }}
        </n-button>
      </div>
      <div class="search-group">
      <div class="search-box">
      <n-input
        v-if="!manageMode || !['packs', 'maintenance'].includes(manageView)"
        v-model:value="query"
        class="search"
        :placeholder="searchPlaceholder"
        aria-label="搜索素材"
        @keyup.enter="runSearchNow"
        @keydown.esc.prevent="clearSearch"
      >
        <template #prefix><AppIcon name="search" /></template>
        <template #suffix>
          <n-button v-if="query" quaternary circle size="small" class="search-clear" aria-label="清空搜索" @click="clearSearch">
            <AppIcon name="close" />
          </n-button>
        </template>
      </n-input>
      </div>
      <n-button v-if="manageMode && !['packs', 'maintenance'].includes(manageView)" size="small" @click="searchLibrary">搜索</n-button>
      <n-button v-if="!manageMode && isLibraryTab" size="small" @click="searchBrowse">搜索</n-button>
      </div>
      </div>
    </div>

    <div class="content">
      <div ref="listColEl" class="list-col">
        <!-- 发现新素材：forge 目录当发现源，链接进立绘库；文件不搬家，库里只记路径。 -->
        <div v-if="!manageMode && discoverOpen" class="manage-panel discover-panel">
          <div class="sec">发现新素材</div>
          <p class="hint">扫描素材目录，挑图入库，不动原文件</p>
          <p v-if="discoverError" class="hint error">{{ discoverError }}</p>
          <p v-else-if="discoverLoading" class="hint">正在发现…</p>
          <template v-else>
            <p v-if="discoverUnavailable.length" class="hint">有{{ discoverUnavailable.length }}个目录不在了：{{ discoverUnavailable.join('、') }}</p>
            <p v-if="discoverTruncated" class="hint">文件太多，先链接这批再发现下一批</p>
            <p v-if="!discoverGroups.length" class="hint empty-note">没有新图片，都在库里了</p>
            <div v-for="group in discoverGroups" :key="group.id" class="discover-group">
              <div class="discover-group-head">
                <n-checkbox
                  :checked="groupAllChecked(group)"
                  aria-label="全选这一组"
                  @update:checked="(v) => toggleDiscoverGroup(group, v)"
                />
                <n-input v-model:value="group.game" class="manage-input discover-field" placeholder="作品名*" aria-label="作品名" />
                <n-input v-model:value="group.character" class="manage-input discover-field" placeholder="角色名*" aria-label="角色名" />
                <span class="batch-info">{{ group.files.filter((f) => f.checked).length }} / {{ group.files.length }}张</span>
              </div>
              <label v-for="file in group.files" :key="file.path" class="discover-file">
                <n-checkbox v-model:checked="file.checked" />
                <span class="discover-file-name">{{ file.name }}</span>
                <span class="batch-info">{{ file.body }} / {{ file.face }} · {{ formatSize(file.size) }}</span>
              </label>
            </div>
            <div class="manage-bar">
              <n-button type="primary" size="small" :disabled="discoverBusy || !discoverCheckedCount" @click="linkDiscovered">
                {{ discoverBusy ? `正在链接…${discoverProgress.done}/${discoverProgress.total}` : `链接选中的${discoverCheckedCount}张` }}
              </n-button>
              <n-button quaternary size="small" @click="discoverOpen = false">关闭</n-button>
            </div>
            <div v-if="discoverResults" class="import-results">
              <p class="hint">链接{{ discoverResults.linked }}张，重复{{ discoverResults.duplicate }}张，警告{{ discoverResults.warning }}张，拒绝{{ discoverResults.rejected }}张</p>
              <p v-for="r in discoverResults.results" :key="r.name" class="hint import-result">
                {{ r.name }}：{{ importStatusText(r.status) }}{{ r.reason ? `——${r.reason}` : '' }}
                <n-button
                  v-if="r.status === 'warning'"
                  quaternary
                  size="small"
                  :disabled="discoverBusy"
                  @click="retryForceLink(r)"
                >
                  仍要链接
                </n-button>
              </p>
            </div>
          </template>
        </div>

        <!-- 管理：立绘库（/api/library）+ 素材包（/api/packs）。浏览 tab 的内容不动。 -->
        <template v-if="manageMode">
          <!-- 图片导入：先弹原生选框（pickImages），选好再填作品/角色/标签提交。
               链接导入（pickLinkImages）共用这块面板，只记路径不复制文件。 -->
          <div v-if="importPanel && !['packs', 'maintenance'].includes(manageView)" class="manage-panel">
            <div class="sec">{{ importDoneCleanly ? (importLinkMode ? '链接完成' : '导入完成') : (importLinkMode ? '链接导入' : '导入图片') }}（{{ importPaths.length }}张）</div>
            <template v-if="!importDoneCleanly">
            <p v-if="importLinkMode" class="hint">只记路径，原文件挪了要重新定位</p>
            <p class="hint manage-paths">{{ importPaths.map((p) => p.split(/[\\/]/).pop()).join('、') }}</p>
            <div class="import-form">
              <label class="field-label" for="import-game">作品名*</label>
              <n-auto-complete id="import-game" v-model:value="importGame" class="manage-input" placeholder="如：千恋万花" :options="works.map((w) => ({ label: w, value: w }))" />
              <label class="field-label" for="import-character">角色名*</label>
              <n-auto-complete id="import-character" v-model:value="importCharacter" class="manage-input" placeholder="如：丛雨" :options="importCharacterOptions.map((name) => ({ label: name, value: name }))" />
              <label class="field-label" for="import-tags">标签</label>
              <n-input id="import-tags" v-model:value="importTags" class="manage-input" placeholder="如：日常，微笑" />
              <n-checkbox v-model:checked="importForce">有警告也导入</n-checkbox>
            </div>
            <p v-if="importError" class="hint error">{{ importError }}</p>
            <div class="manage-bar">
              <n-button type="primary" size="small" :disabled="importBusy || !importReady" @click="commitImport">
                {{ importBusy ? '正在导入…' : importLinkMode ? '确认链接' : '确认导入' }}
              </n-button>
              <n-button quaternary size="small" :disabled="importBusy" @click="closeImportPanel">取消</n-button>
            </div>
            </template>
            <div v-if="importResults" class="import-results">
              <p class="hint">{{ importLinkMode ? '链接' : '导入' }}{{ importResults.imported }}张，重复{{ importResults.duplicate }}张，警告{{ importResults.warning }}张，拒绝{{ importResults.rejected }}张</p>
              <p v-for="r in importResults.results" :key="r.name" class="hint import-result">
                {{ r.name }}：{{ importStatusText(r.status) }}{{ r.reason ? `——${r.reason}` : '' }}
                <n-button
                  v-if="r.status === 'warning'"
                  quaternary
                  size="small"
                  :disabled="importBusy"
                  @click="retryForceImport(r.name)"
                >
                  {{ importLinkMode ? '仍要链接' : '仍要导入' }}
                </n-button>
              </p>
              <div v-if="importDoneCleanly" class="manage-bar">
                <n-button type="primary" size="small" @click="closeImportPanel">完成</n-button>
              </div>
            </div>
          </div>

          <!-- 素材包管理 -->
          <template v-if="manageView === 'packs'">
            <div class="manage-bar">
              <n-button type="primary" size="small" @click="openPackImport">导入素材包</n-button>
              <n-button quaternary size="small" :disabled="packBusy || rescanBusy" @click="requestRescan($event)">
                {{ rescanBusy ? '正在重启…' : rescanArmed ? '确认重启重扫' : '重扫素材（会重启）' }}
              </n-button>
            </div>
            <div v-if="packPanel" class="manage-panel">
              <div class="sec">导入素材包</div>
              <p class="hint">填zip或解包目录路径。只认.zip，rar和7z先转zip</p>
              <div class="import-form">
                <label class="field-label" for="pack-path">路径</label>
                <n-input id="pack-path" v-model:value="packPath" class="manage-input pack-path-input" placeholder="粘贴素材包zip或目录的完整路径" spellcheck="false" @keyup.enter="previewPack" />
                <n-button quaternary size="small" :disabled="packBusy || packPicking" @click="browsePackZip">{{ packPicking ? '正在选择…' : '选压缩包' }}</n-button>
                <n-button quaternary size="small" :disabled="packBusy || packPicking" @click="browsePackDir">选目录</n-button>
              </div>
              <p v-if="packError" class="hint error">{{ packError }}</p>
              <div class="manage-bar">
                <n-button quaternary size="small" :disabled="packBusy || !packPath.trim()" @click="previewPack">预览</n-button>
                <n-button type="primary" size="small" :disabled="packBusy || !packAnalysis?.ok" @click="importPack('copy')">复制导入</n-button>
                <n-button quaternary size="small" :disabled="packBusy || !packAnalysis?.ok" @click="importPack('link')">链接导入（仅目录）</n-button>
                <n-button quaternary size="small" :disabled="packBusy" @click="closePackPanel">取消</n-button>
              </div>
              <div v-if="packAnalysis" class="import-results">
                <p class="hint">包名：{{ packAnalysis.packName || '—' }}</p>
                <p class="hint">
                  内容：{{ packAnalysis.pbdCount }}个.pbd，{{ packAnalysis.txtCount }}个.txt，{{ packAnalysis.pngCount }}张PNG，共
                  {{ packAnalysis.fileCount }}个文件（{{ formatSize(packAnalysis.totalBytes) }}）
                </p>
                <p v-if="packAnalysis.games?.length" class="hint">作品：{{ packAnalysis.games.join('、') }}</p>
                <p v-if="packAnalysis.existing" class="hint error">
                  同名包装过了，导入会覆盖
                  <n-checkbox v-model:checked="packConfirmUpdate">确认覆盖</n-checkbox>
                </p>
                <p v-for="err in packAnalysis.errors" :key="err" class="hint error">{{ err }}</p>
              </div>
            </div>
            <p v-if="packsError" class="hint error">{{ packsError }}</p>
            <p v-else-if="packsLoading" class="hint">正在读素材包…</p>
            <p v-else-if="!packs.length" class="hint empty-note">还没有素材包。点“导入素材包”</p>
            <div v-else class="pack-list">
              <div
                v-for="pack in packs"
                :key="pack.name"
                class="pack-row"
                :class="{ current: selectedPack?.name === pack.name }"
                @click="selectPack(pack)"
              >
                <span class="pack-name">{{ pack.name }}</span>
                <span class="pack-path">{{ pack.path }}</span>
                <span class="pack-source">{{ pack.source === 'link' ? '链接' : '本地' }}</span>
                <n-button
                  v-if="pack.source === 'link'"
                  quaternary
                  size="small"
                  :disabled="packBusy"
                  @click.stop="removePackLink(pack)"
                >
                  移除链接
                </n-button>
                <n-button v-else quaternary size="small" :disabled="packBusy" @click.stop="requestDeletePack(pack, $event)">
                  {{ deletingPackName === pack.name ? '正在删除…' : confirmDeletePack === pack.name ? '确认删除' : '删除' }}
                </n-button>
              </div>
            </div>
            <p v-if="packMessage" class="hint">{{ packMessage }}</p>
          </template>

          <!-- 图片库维护：先扫描，明确数量和体积，再二次确认清理。 -->
          <template v-else-if="manageView === 'maintenance'">
            <div class="manage-panel maintenance-panel">
              <div class="sec">图片库维护</div>
              <p class="hint">找出没被引用的图片和缩略图</p>
              <div class="manage-bar">
                <n-button type="primary" size="small" :disabled="orphanBusy" @click="scanOrphans">
                  {{ orphanBusy && !orphanReport ? '正在扫描…' : orphanReport ? '重新扫描' : '扫描未入库文件' }}
                </n-button>
              </div>
              <p v-if="orphanError" class="hint error">{{ orphanError }}</p>
              <template v-if="orphanReport">
                <p class="hint maintenance-summary">
                  找到{{ orphanReport.total }}个文件，图片{{ orphanReport.images }}个、缩略图{{ orphanReport.thumbs }}个，共{{ formatSize(orphanReport.bytes) }}。
                </p>
                <p v-if="!orphanReport.total" class="hint empty-note">没有可清理的文件</p>
                <template v-else>
                  <div class="orphan-preview">
                    <p v-for="name in orphanReport.preview" :key="name" class="hint">{{ name }}</p>
                    <p v-if="orphanReport.total > orphanReport.preview.length" class="hint">仅显示前{{ orphanReport.preview.length }}个文件名。</p>
                  </div>
                  <p class="hint error">清理后无法恢复，已入库素材和链接文件不受影响</p>
                  <div class="manage-bar">
                    <n-button quaternary size="small" :disabled="orphanBusy" @click="cleanOrphans($event)">
                      {{ orphanCleanArmed ? '确认永久清理' : '清理这些文件' }}
                    </n-button>
                    <n-button v-if="orphanCleanArmed" quaternary size="small" @click="orphanCleanArmed = false">取消</n-button>
                  </div>
                </template>
              </template>
            </div>
          </template>

          <!-- 立绘管理：全部 / 收藏 / 回收站 -->
          <template v-else>
            <div class="manage-bar manage-split">
              <div class="manage-group">
                <n-button type="primary" size="small" :disabled="importPicking || importBusy" @click="pickImages">导入图片</n-button>
                <n-button secondary size="small" :disabled="importPicking || importBusy" @click="pickLinkImages">链接导入</n-button>
              </div>
              <div class="manage-group">
                <template v-if="selectedIds.length">
                  <span class="batch-info">已选{{ selectedIds.length }}张</span>
                  <n-button v-if="manageView !== 'trash'" secondary size="small" :disabled="batchBusy" @click="batchFavorite(true)">收藏</n-button>
                  <n-button v-if="manageView !== 'trash'" secondary size="small" :disabled="batchBusy" @click="batchFavorite(false)">取消收藏</n-button>
                  <n-button v-if="manageView !== 'trash'" type="error" secondary size="small" :disabled="batchBusy" @click="batchTrash">移入回收站</n-button>
                  <n-button v-if="manageView === 'trash'" type="primary" secondary size="small" :disabled="batchBusy" @click="batchRestore">恢复</n-button>
                  <n-button v-if="manageView === 'trash'" type="error" size="small" :disabled="batchBusy" @click="batchDelete($event)">
                    {{ batchDeleteArmed ? '确认彻底删除' : '彻底删除' }}
                  </n-button>
                  <n-button quaternary size="small" @click="clearSelection">取消选择</n-button>
                </template>
                <n-button v-else secondary size="small" :disabled="!libraryItems.length" @click="selectAllLoaded">全选本页</n-button>
              </div>
            </div>
            <p v-if="manageError" class="hint error">{{ manageError }}</p>
            <p v-else-if="manageLoading && !manageLoaded" class="hint">正在读立绘库…</p>
            <div v-else-if="!libraryItems.length" class="empty-state">
              <p class="hint empty-note">{{ manageEmptyText }}</p>
              <div class="empty-actions">
                <n-button v-if="query" quaternary size="small" @click="clearSearch">清空搜索</n-button>
                <n-button v-else-if="manageView === 'favorite'" quaternary size="small" @click="switchManageView('all')">看全部</n-button>
                <n-button v-else-if="manageView === 'all'" quaternary size="small" @click="pickImages">导入图片</n-button>
              </div>
            </div>
            <div v-else class="asset-grid" :class="{ refreshing: manageLoading }" :aria-busy="manageLoading">
              <div
                v-for="item in libraryItems"
                :key="item.id"
                class="asset-item manage-card"
                :class="{ current: selectedLibrary?.id === item.id }"
                :title="libraryCardLabel(item)"
                @click="selectLibraryItem(item)"
              >
                <n-checkbox
                  class="manage-check"
                  :checked="selectedIds.includes(item.id)"
                  aria-label="选择这张立绘"
                  @click.stop
                  @update:checked="() => toggleSelect(item.id)"
                />
                <img :src="libraryThumbUrl(item.id, manageView === 'trash')" :alt="item.displayName || item.character" loading="lazy" />
                <span>{{ libraryCardLabel(item) }}</span>
                <span class="audio-meta">{{ item.game }} · {{ item.character }}</span>
                <span v-if="item.tags?.length" class="tag-row">
                  <n-tag v-for="t in item.tags" :key="t" size="small">{{ t }}</n-tag>
                </span>
                <span v-if="item.missing" class="audio-meta">源文件找不到了</span>
                <n-button
                  quaternary
                  size="small"
                  class="manage-star"
                  :aria-label="item.favorite ? '取消收藏' : '收藏'"
                  @click.stop="toggleFavorite(item)"
                >
                  <template #icon><AppIcon :name="item.favorite ? 'star-filled' : 'star'" /></template>{{ item.favorite ? '已收藏' : '收藏' }}
                </n-button>
              </div>
            </div>
            <AssetPagination
              v-if="managePageCount > 1"
              :page="managePage"
              :page-count="managePageCount"
              :busy="manageLoading"
              label="管理列表分页"
              @change="goManagePage"
            />
            <p v-if="libraryTotal" class="emoji-page-summary">第{{ managePage }}/{{ managePageCount }}页 · 共{{ libraryTotal }}张</p>
            <p v-if="batchMessage" class="hint">{{ batchMessage }}</p>
          </template>
        </template>

        <!-- 表情包：和导出页共用同一个表情包库，支持改库路径、收藏和跳去讲故事。
             张数 tab 角标里已经有了，这里不再写一遍；库路径平时收起，点“更换库”才出来。 -->
        <template v-else-if="tab === 'emoji'">
          <div class="emoji-library-head">
            <h3>表情包素材库</h3>
            <div class="emoji-library-actions">
              <n-button size="small" @click="openEmojiFolder">打开文件夹</n-button>
              <n-button size="small" :aria-expanded="emojiRootOpen" @click="emojiRootOpen = !emojiRootOpen">更换库</n-button>
              <n-button type="primary" size="small" @click="router.push('/export')">去表情包讲故事</n-button>
            </div>
          </div>
          <div v-if="emojiRootOpen" class="emoji-root-panel">
            <label class="emoji-root-field">
              <span>库路径</span>
              <n-input v-model:value="emojiRootInput" class="emoji-root-input" spellcheck="false" aria-label="表情包库路径" />
            </label>
            <n-button quaternary size="small" :disabled="emojiSaving || emojiLoading || emojiBrowsing" @click="browseEmojiRoot">{{ emojiBrowsing ? '正在选择…' : '浏览…' }}</n-button>
            <n-button quaternary size="small" :disabled="emojiSaving || emojiLoading || !emojiRootInput.trim()" @click="saveEmojiRoot">
              {{ emojiSaving ? '正在切换…' : '切换库' }}
            </n-button>
          </div>
          <div class="emoji-library-tools">
            <n-select :value="emojiCategory" class="emoji-category-select" aria-label="表情包分类" :options="[{ label: '全部', value: 'all' }, { label: 'Galgame', value: 'galgame' }, { label: '其他角色', value: 'other' }]" @update:value="(v) => { emojiCategory = v; loadEmojiAssets({ page: 1 }) }" />
          </div>
          <p v-if="emojiError" class="hint error">{{ emojiError }}</p>
          <p v-else-if="emojiLoading && !emojiLoaded" class="hint">正在读表情包库…</p>
          <div v-else-if="!filteredEmoji.length" class="empty-state">
            <p class="hint empty-note">{{ emojiEmptyText }}</p>
            <div class="empty-actions">
              <n-button v-if="query" quaternary size="small" @click="clearSearch">清空搜索</n-button>
              <n-button v-else-if="emojiFavoriteOnly" quaternary size="small" @click="toggleEmojiFavoriteOnly">看全部</n-button>
              <template v-else>
                <n-button quaternary size="small" @click="emojiRootOpen = true">更换库</n-button>
                <n-button quaternary size="small" @click="openEmojiFolder">打开文件夹</n-button>
              </template>
            </div>
          </div>
          <div
            v-else
            ref="emojiGridEl"
            class="library-emoji-grid"
            :class="{ refreshing: emojiLoading }"
            :aria-busy="emojiLoading"
            @keydown.arrow-left.prevent="stepEmoji(-1)"
            @keydown.arrow-right.prevent="stepEmoji(1)"
          >
            <div
              v-for="item in filteredEmoji"
              :key="item.id"
              class="library-emoji-card"
              :class="{ favorite: item.favorite, current: currentEmoji?.id === item.id }"
              role="button"
              tabindex="0"
              :title="item.name"
              :aria-label="`预览${item.name}`"
              @click="selectedEmoji = item"
              @keydown.enter.prevent="selectedEmoji = item"
              @keydown.space.prevent="selectedEmoji = item"
            >
              <img :src="item.thumbUrl || item.url" :alt="item.name" loading="lazy" decoding="async" />
              <span>{{ item.name }}</span>
              <small>{{ item.category === 'galgame' ? 'Galgame' : '其他角色' }}</small>
              <n-button
                quaternary
                size="small"
                class="emoji-star"
                :aria-label="item.favorite ? '取消收藏' : '收藏'"
                :disabled="emojiFavId === item.id"
                @click.stop="toggleEmojiFavorite(item)"
              >
                <AppIcon :name="item.favorite ? 'star-filled' : 'star'" />
              </n-button>
            </div>
          </div>
          <AssetPagination
            v-if="emojiLibrary.total"
            :page="emojiPage"
            :page-count="emojiPageCount"
            :busy="emojiLoading"
            label="表情包分页"
            @change="goEmojiPage"
          />
          <p v-if="emojiLibrary.total" class="emoji-page-summary">第{{ emojiPage }}/{{ emojiPageCount }}页</p>
        </template>

        <!-- 立绘 / 背景：读立绘库（GET /api/library），不是 forge 实时扫。
             立绘 tab 按作品/角色筛（顶栏下拉框），背景 tab = 背景 + 道具 两次查询拼起来。 -->
        <template v-else-if="isLibraryTab">
          <p v-if="browseError" class="hint error">{{ browseError }}</p>
          <p v-else-if="browseLoading && !browseLoaded" class="hint">正在读立绘库…</p>
          <div v-else-if="!browseItems.length" class="empty-state">
            <p class="hint empty-note">
              {{ browseSearch ? noMatchText(browseSearch) : browseFavoriteOnly ? (tab === 'sprite' ? '这个角色还没有收藏的立绘' : '还没有收藏的背景') : emptyText(tab, '') }}
            </p>
            <div class="empty-actions">
              <n-button v-if="browseSearch" quaternary size="small" @click="clearSearch">清空搜索</n-button>
              <n-button v-else-if="browseFavoriteOnly" quaternary size="small" @click="toggleBrowseFavoriteOnly">看全部</n-button>
              <template v-else>
                <n-button quaternary size="small" :disabled="discoverLoading" @click="openDiscover">发现新素材</n-button>
                <n-button v-if="tab === 'sprite'" type="primary" size="small" @click="importFromBrowse">导入图片</n-button>
              </template>
            </div>
          </div>
          <div v-else class="asset-grid" :class="{ refreshing: browseLoading }" :aria-busy="browseLoading">
            <div
              v-for="item in browseItems"
              :key="item.id"
              class="asset-item"
              :class="{ current: selectedLibrary?.id === item.id }"
              :title="libraryCardLabel(item)"
              @click="selectLibraryItem(item)"
            >
              <img :src="libraryThumbUrl(item.id)" :alt="libraryCardLabel(item)" loading="lazy" />
              <span>{{ libraryCardLabel(item) }}</span>
              <span class="audio-meta">{{ item.game }} · {{ item.character }}</span>
              <span v-if="item.tags?.length" class="tag-row">
                <n-tag v-for="t in item.tags" :key="t" size="small">{{ t }}</n-tag>
              </span>
              <span v-if="item.missing" class="audio-meta">源文件找不到了</span>
              <n-button
                quaternary
                size="small"
                class="manage-star"
                :aria-label="item.favorite ? '取消收藏' : '收藏'"
                @click.stop="toggleFavorite(item)"
              >
                <template #icon><AppIcon :name="item.favorite ? 'star-filled' : 'star'" /></template>{{ item.favorite ? '已收藏' : '收藏' }}
              </n-button>
            </div>
          </div>
          <AssetPagination
            v-if="browsePageCount > 1"
            :page="browsePage"
            :page-count="browsePageCount"
            :busy="browseLoading"
            label="素材分页"
            @change="goBrowsePage"
          />
          <p v-if="browseTotal" class="emoji-page-summary">第{{ browsePage }}/{{ browsePageCount }}页 · 共{{ browseTotal }}张</p>
        </template>

        <!-- BGM / 音效：只读文件 + 素材档案；卡片可直接收藏，勾选后批量改标签。 -->
        <template v-else>
          <div v-if="selectedAudioKeys.length" class="manage-bar audio-batch-bar">
            <span class="batch-info">已选{{ selectedAudioKeys.length }}段音频</span>
            <n-input v-model:value="audioBatchTags" class="manage-input audio-batch-tags" placeholder="追加标签，逗号分隔" aria-label="批量追加标签" />
            <n-button type="primary" size="small" :disabled="audioBusy || !parseTags(audioBatchTags).length" @click="batchAddAudioTags">
              追加标签
            </n-button>
            <n-button quaternary size="small" :disabled="audioBusy" @click="batchAudioFavorite(true)">收藏</n-button>
            <n-button quaternary size="small" :disabled="audioBusy" @click="batchAudioFavorite(false)">取消收藏</n-button>
            <n-button quaternary size="small" @click="clearAudioSelection">取消选择</n-button>
          </div>
          <p v-if="audioError" class="hint error">{{ audioError }}</p>
          <p v-else-if="audioLoading" class="hint">正在读{{ tab === 'bgm' ? 'BGM' : '音效' }}库…</p>
          <div v-else-if="!filteredAudio.length" class="empty-state">
            <p class="hint empty-note">
              {{ query ? noMatchText(query) : audioFavoriteOnly ? '这一类还没有收藏音频' : emptyText(tab, '') }}
            </p>
            <div class="empty-actions">
              <n-button v-if="query" quaternary size="small" @click="clearSearch">清空搜索</n-button>
              <n-button v-else-if="audioFavoriteOnly" quaternary size="small" @click="audioFavoriteOnly = false">看全部</n-button>
              <n-button v-else-if="audioRoot" quaternary size="small" @click="openAudioFolder">打开文件夹</n-button>
            </div>
          </div>
          <div v-else class="asset-grid audio-grid">
            <div
              v-for="item in visibleAudio"
              :key="item.key"
              class="asset-item audio-card manage-card"
              :class="{ current: currentAudio?.key === item.key }"
              :title="item.displayName || item.name"
              @click="selectFileItem(tab, item)"
            >
              <n-checkbox
                class="manage-check"
                :checked="selectedAudioKeys.includes(item.key)"
                aria-label="选择这段音频"
                @click.stop
                @update:checked="() => toggleAudioSelection(item.key)"
              />
              <span class="audio-icon" aria-hidden="true"><AppIcon name="music" /></span>
              <span>{{ item.displayName || item.name }}</span>
              <span class="audio-meta">{{ item.group || '未分组' }}{{ item.size ? ` · ${formatSize(item.size)}` : '' }}</span>
              <span v-if="item.tags?.length" class="tag-row">
                <n-tag v-for="t in item.tags" :key="t" size="small">{{ t }}</n-tag>
              </span>
              <div class="audio-card-actions">
                <n-button quaternary size="small" class="audio-play" @click.stop="toggleAudioPlay(item)">
                  {{ playingPath === item.path ? '停止' : '试听' }}
                </n-button>
                <n-button
                  quaternary
                  size="small"
                  class="manage-star"
                  :aria-label="item.favorite ? '取消收藏音频' : '收藏音频'"
                  @click.stop="toggleAudioFavorite(item)"
                >
                  <AppIcon :name="item.favorite ? 'star-filled' : 'star'" />
                </n-button>
              </div>
            </div>
          </div>
          <AssetPagination
            v-if="audioPageCount > 1"
            :page="audioPage"
            :page-count="audioPageCount"
            label="音频分页"
            @change="goAudioPage"
          />
          <p v-if="filteredAudio.length" class="emoji-page-summary">第{{ audioPage }}/{{ audioPageCount }}页 · 共{{ filteredAudio.length }}段</p>
        </template>
      </div>

      <!-- 预览：大图或试听；没选中时只给一句话提示 -->
      <aside class="preview-col">
        <div class="sec">预览</div>
        <template v-if="manageMode && manageView === 'packs'">
          <template v-if="!selectedPack">
            <p class="hint">选素材包看详情。导入后要重启</p>
          </template>
          <template v-else>
            <p class="preview-title">{{ selectedPack.name }}</p>
            <p class="hint">{{ selectedPack.source === 'link' ? '链接包，文件在原地' : '本地包，已复制进sprite-packs' }}</p>
            <p class="hint">{{ selectedPack.path }}</p>
            <div class="manage-bar">
              <n-button
                v-if="selectedPack.source === 'link'"
                quaternary
                size="small"
                @click="removePackLink(selectedPack)"
              >
                移除链接
              </n-button>
              <n-button v-else quaternary size="small" :disabled="packBusy" @click="requestDeletePack(selectedPack, $event)">
                {{ deletingPackName === selectedPack.name ? '正在删除…' : confirmDeletePack === selectedPack.name ? '确认删除' : '删除这个包' }}
              </n-button>
            </div>
          </template>
        </template>
        <template v-else-if="manageMode && manageView === 'maintenance'">
          <p class="preview-title">清理范围</p>
          <p class="hint">只清库里没被引用的图片和缩略图，不碰外部目录和链接文件</p>
        </template>
        <template v-else-if="!manageMode && currentEmoji">
          <img class="preview-img" :src="currentEmoji.url || currentEmoji.thumbUrl" :alt="currentEmoji.name" />
          <!-- 一张张翻着看：按钮点，或者焦点在图墙上时按左右方向键。 -->
          <div class="preview-nav">
            <n-button quaternary size="small" class="nav-btn" aria-label="上一张" :disabled="emojiLoading || !hasEmojiNeighbor(-1)" @click="stepEmoji(-1)">
              <AppIcon name="chevron-left" />
            </n-button>
            <p class="preview-title">{{ currentEmoji.name }}</p>
            <n-button quaternary size="small" class="nav-btn" aria-label="下一张" :disabled="emojiLoading || !hasEmojiNeighbor(1)" @click="stepEmoji(1)">
              <AppIcon name="chevron-right" />
            </n-button>
          </div>
          <p class="hint">
            {{ currentEmoji.category === 'galgame' ? 'Galgame' : '其他角色' }}{{ currentEmoji.size ? ` · ${formatSize(currentEmoji.size)}` : '' }} · 第{{ emojiIndex + 1 }}张
          </p>
          <div class="manage-bar">
            <n-button quaternary size="small" :disabled="emojiFavId === currentEmoji.id" @click="toggleEmojiFavorite(currentEmoji)">
              <template #icon><AppIcon :name="currentEmoji.favorite ? 'star-filled' : 'star'" /></template>{{ currentEmoji.favorite ? '取消收藏' : '收藏' }}
            </n-button>
            <n-button quaternary size="small" @click="revealEmoji(currentEmoji)">在文件夹中显示</n-button>
          </div>
        </template>
        <template v-else-if="selectedLibrary">
          <img class="preview-img" :src="libraryImageUrl(selectedLibrary.id, manageMode && manageView === 'trash')" :alt="libraryCardLabel(selectedLibrary)" />
          <p class="preview-title">{{ libraryCardLabel(selectedLibrary) }}</p>
          <p class="hint">{{ selectedLibrary.game }} · {{ selectedLibrary.character }}{{ selectedLibrary.body && selectedLibrary.body !== 'manual' ? ` · ${stripCharPrefix(selectedLibrary.body, selectedLibrary.character)}` : '' }} · {{ stripCharPrefix(selectedLibrary.face, selectedLibrary.character) }}</p>
          <p v-if="selectedLibrary.note" class="hint">{{ selectedLibrary.note }}</p>
          <p v-if="selectedLibrary.missing" class="hint error">源文件找不到了，只剩索引</p>
          <!-- 失联修复：重新定位（原生选框挑新位置）或直接删行。 -->
          <div v-if="selectedLibrary.missing" class="manage-bar">
            <n-button type="primary" size="small" :disabled="relocateBusy || importPicking" @click="relocateSelected">
              {{ relocateBusy ? '正在定位…' : '重新定位' }}
            </n-button>
            <n-button quaternary size="small" :disabled="trashingId === selectedLibrary.id" @click="trashOne(selectedLibrary)">删行</n-button>
          </div>
          <div class="manage-bar">
            <n-button quaternary size="small" @click="toggleFavorite(selectedLibrary)">
              <template #icon><AppIcon :name="selectedLibrary.favorite ? 'star-filled' : 'star'" /></template>{{ selectedLibrary.favorite ? '取消收藏' : '收藏' }}
            </n-button>
            <n-button quaternary size="small" @click="revealSelected">在文件夹中显示</n-button>
          </div>
          <template v-if="manageMode">
            <label class="field-label" for="tag-editor">标签，逗号分隔</label>
            <div class="tag-editor">
              <n-input id="tag-editor" v-model:value="tagDraft" class="manage-input" placeholder="如：日常，微笑" @keyup.enter="saveTags" />
              <n-button type="primary" size="small" @click="saveTags">保存标签</n-button>
            </div>
            <div class="manage-bar">
              <n-button v-if="manageView !== 'trash'" quaternary size="small" :disabled="trashingId === selectedLibrary.id" @click="trashOne(selectedLibrary)">移入回收站</n-button>
              <template v-else>
                <n-button quaternary size="small" :disabled="restoringId === selectedLibrary.id" @click="restoreOne(selectedLibrary)">恢复</n-button>
                <n-button quaternary size="small" :disabled="deletingId === selectedLibrary.id" @click="deleteOne(selectedLibrary, $event)">
                  {{ deletingId === selectedLibrary.id ? '正在删除…' : confirmDeleteId === selectedLibrary.id ? '确认彻底删除' : '彻底删除' }}
                </n-button>
              </template>
            </div>
          </template>
          <div v-else class="manage-bar">
            <n-button quaternary size="small" :disabled="trashingId === selectedLibrary.id" @click="trashOne(selectedLibrary)">移入回收站</n-button>
          </div>
        </template>
        <template v-else-if="!currentAudio">
          <p class="hint">没有选中素材</p>
        </template>
        <template v-else>
          <p class="preview-title">{{ currentAudio.displayName || currentAudio.name }}</p>
          <p class="hint">{{ currentAudio.group || '未分组' }} · {{ formatSize(currentAudio.size) }}</p>
          <div class="manage-bar">
            <n-button type="primary" size="small" @click="toggleAudioPlay(currentAudio)">
              {{ playingPath === currentAudio.path ? '停止试听' : '试听' }}
            </n-button>
            <n-button quaternary size="small" :disabled="audioBusy" @click="toggleAudioFavorite(currentAudio)">
              <template #icon><AppIcon :name="currentAudio.favorite ? 'star-filled' : 'star'" /></template>{{ currentAudio.favorite ? '取消收藏' : '收藏' }}
            </n-button>
          </div>
          <div class="audio-editor">
            <label class="field-label" for="audio-name-editor">显示名，不改原文件名</label>
            <n-input id="audio-name-editor" v-model:value="audioNameDraft" class="manage-input" placeholder="留空则显示原文件名" @keyup.enter="saveAudioDetails" />
            <label class="field-label" for="audio-tag-editor">标签，逗号分隔</label>
            <n-input id="audio-tag-editor" v-model:value="audioTagDraft" class="manage-input" placeholder="如：日常，舒缓" @keyup.enter="saveAudioDetails" />
            <n-button type="primary" size="small" :disabled="audioBusy" @click="saveAudioDetails">
              {{ audioBusy ? '正在保存…' : '保存音频信息' }}
            </n-button>
          </div>
          <p class="hint">只改显示名、标签和收藏，不动原音频</p>
        </template>
      </aside>
    </div>

    <audio ref="audioEl" preload="none" @ended="playingPath = ''" />
  </div>
</template>

<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch }from 'vue'
import { NAutoComplete, NButton, NCheckbox, NInput, NSelect, NTab, NTabs, NTag }from 'naive-ui'
import { humanError }from '../utils/humanError.js'
import { useRoute, useRouter }from 'vue-router'
import { useUiStore }from '../stores/ui.js'
import AppIcon from '../components/AppIcon.vue'
import AssetPagination from '../components/AssetPagination.vue'
import { openFolder }from '../api/export.js'
import {
  favoriteEmojiStoryAsset,
  listEmojiStoryAssets,
  revealEmojiStoryAsset,
  setEmojiStoryRoot,
}from '../api/emojiStory.js'
import {
  ASSET_TABS,
  TAB_KIND,
  classifyDiscoverRoots,
  deriveLinkFields,
  emptyText,
  filterItems,
  isBackgroundGame,
  libraryCardLabel,
  stripCharPrefix,
  noMatchText,
}from '../utils/assets.js'
import { assetMediaUrl, listAssets, updateAssetBatch, updateAssetCard }from '../api/cast.js'
import {
  choosePackZip,
  cleanLibraryOrphans,
  commitLibraryImport,
  deleteLibraryItem,
  discoverLibrary,
  libraryImageUrl,
  libraryThumbUrl,
  linkLibraryImport,
  listLibraryItems,
  listPacks,
  packAction,
  pickImportImages,
  relocateLibraryItem,
  rescanLibrary,
  restoreLibraryItem,
  revealLibraryItem,
  scanLibraryOrphans,
  trashLibraryItem,
  updateLibraryItem,
}from '../api/library.js'
import { chooseFolder }from '../api/settings.js'

const ui = useUiStore()
const route = useRoute()
const router = useRouter()

const assetsRoot = computed(() => (typeof route.query.assetsRoot === 'string' ? route.query.assetsRoot : ''))

const tab = ref(
  ASSET_TABS.some((t) => t.id === route.query.tab) ? route.query.tab : 'sprite',
)
// R39 深链：立绘合成空态的「去素材库导入素材包」带 ?manage=packs 跳过来，
// 意图明确——进页面就要「管理 → 素材包」。只在这里读一次（不是 watch），
// 之后用户在页面里切换管理视图的行为完全不受影响。
const deepLinkPacks = route.query.manage === 'packs'
const query = ref('')
const audioEl = ref(null)

// 预览选中项：音频行 {kind:'bgm'|'sfx', name, displayName, group, path, size, key}；
// 立绘/背景行走 selectedLibrary（管理也用它，见下面）。
const selected = ref(null)
const playingPath = ref('')
const listColEl = ref(null)
const emojiGridEl = ref(null)

// 翻页、换筛选后列表从顶部开始看，不停在上一页滚到的位置。
function scrollListTop() {
  nextTick(() => {
    if (listColEl.value) listColEl.value.scrollTop = 0
  })
}

// ---- 搜索：边打边搜（停手350毫秒再发请求），回车立刻搜，Esc 或 × 清空。
//   BGM / 音效是前端即时过滤，不用发请求。
let searchTimer = 0
const SEARCH_DELAY = 350

// 立绘 tab 的搜索只在当前作品/角色的范围里搜（列表本来就按它筛着），
// 占位里把范围写出来，免得搜不到别的角色的那张，以为库里有问题。
const searchPlaceholder = computed(() => {
  if (manageMode.value) return '搜作品、角色、标签、备注'
  if (isLibraryTab.value) {
    if (tab.value !== 'sprite') return '搜分组、标签'
    return selectedRole.value ? `在“${selectedRole.value}”里搜表情、标签` : '搜表情、标签'
  }
  return tab.value === 'emoji' ? '搜表情名 / 分类…' : '搜名字 / 分组 / 标签…'
})

function runSearchNow() {
  if (manageMode.value) {
    void searchLibrary()
  }else if (isLibraryTab.value) {
    void searchBrowse()
  }else if (tab.value === 'emoji') {
    void loadEmojiAssets({ page: 1 })
  }
}

function clearSearch() {
  if (!query.value) return
  clearTimeout(searchTimer)
  query.value = ''
  if (manageMode.value) void searchLibrary()
  else if (isLibraryTab.value) void searchBrowse()
  else if (tab.value === 'emoji' && emojiAppliedSearch.value) void loadEmojiAssets({ page: 1 })
}

onBeforeUnmount(() => {
  clearTimeout(searchTimer)
  for (const timer of armTimers.values()) clearTimeout(timer)
})

watch(query, () => {
  if (manageMode.value) return
  clearTimeout(searchTimer)
  // 定时器到点再比对：中途按了回车或点了清空，这里就发现“已经搜过了”，不再重复请求。
  searchTimer = setTimeout(() => {
    const next = query.value.trim()
    const applied = tab.value === 'emoji' ? emojiAppliedSearch.value : isLibraryTab.value ? browseSearch.value : next
    if (next === applied) return
    runSearchNow()
  }, SEARCH_DELAY)
})

// ---- 浏览（方案 B 二期）：立绘 / 背景 tab 读立绘库（GET /api/library），
//   自有行和链接行同一张表；BGM / 音效还走 forge-assets（音频进不了图片库）。
const isLibraryTab = computed(() => tab.value === 'sprite' || tab.value === 'background')
const emojiAssets = ref([])
const emojiLibrary = ref({})
const emojiLoading = ref(false)
const emojiError = ref('')
const emojiRootInput = ref('')
// 库路径那一行平时收着，点“更换库”才展开
const emojiRootOpen = ref(false)
// 预览栏里选中的表情；真正显示哪一张看下面的 currentEmoji。
const selectedEmoji = ref(null)
const emojiSaving = ref(false)
const emojiLoaded = ref(false)
const emojiPage = ref(1)
const emojiAppliedSearch = ref('')
const emojiPageSize = 24
let emojiLoadSeq = 0
const emojiFavoriteOnly = ref(false)
const emojiCategory = ref('all')
const filteredEmoji = computed(() => {
  const q = query.value.trim().toLowerCase()
  return emojiAssets.value.filter((item) => {
    if (emojiFavoriteOnly.value && !item.favorite) return false
    if (emojiCategory.value !== 'all' && item.category !== emojiCategory.value) return false
    const categoryLabel = item.category === 'galgame' ? 'galgame' : '其他角色'
    return !q || item.name.toLowerCase().includes(q) || item.id.toLowerCase().includes(q) || categoryLabel.toLowerCase().includes(q)
  })
})

// 预览栏里显示的那一张：必须是当前筛选结果里的。换了分类、搜索、只看收藏或翻页后
// 它不在列表里了，这里自然就是 null，预览栏跟着清空，不会挂着一张列表里已经没有的图。
const currentEmoji = computed(() => (
  filteredEmoji.value.find((entry) => entry.id === selectedEmoji.value?.id) || null
))
const emojiIndex = computed(() => (
  filteredEmoji.value.findIndex((entry) => entry.id === currentEmoji.value?.id)
))
// 换库路径的原生文件夹框开着的时候，别让“切换库”再发请求。
const emojiBrowsing = ref(false)
// 正在改收藏的那一张：挡住连点，免得连点两下等于没点。
const emojiFavId = ref('')
const emojiEmptyText = computed(() => {
  if (query.value.trim()) return noMatchText(query.value.trim())
  if (emojiFavoriteOnly.value) return '还没有收藏的表情'
  return '这个表情包库里还没有图片'
})

// 往左/右还有没有下一张：本页里有就是，页首/页尾看还有没有上一页/下一页。
function hasEmojiNeighbor(delta) {
  if (!filteredEmoji.value.length) return false
  if (emojiIndex.value < 0) return true
  if (emojiIndex.value + delta >= 0 && emojiIndex.value + delta < filteredEmoji.value.length) return true
  const page = emojiPage.value + delta
  return page >= 1 && page <= emojiPageCount.value
}

// 一张张翻着看。翻到页首/页尾再翻就是换页，换过去接着选到那张。
async function stepEmoji(delta) {
  const list = filteredEmoji.value
  if (!list.length || emojiLoading.value) return
  if (emojiIndex.value < 0) {
    selectedEmoji.value = delta > 0 ? list[0] : list[list.length - 1]
  }else {
    const next = emojiIndex.value + delta
    if (next >= 0 && next < list.length) {
      selectedEmoji.value = list[next]
    }else {
      const page = emojiPage.value + delta
      if (page < 1 || page > emojiPageCount.value) return
      await loadEmojiAssets({ page })
      const fresh = filteredEmoji.value
      if (!fresh.length) return
      selectedEmoji.value = delta > 0 ? fresh[0] : fresh[fresh.length - 1]
    }
  }
  // 焦点跟着挪到新选中的卡上，接着按方向键能一直翻。
  nextTick(() => {
    emojiGridEl.value?.querySelector('.library-emoji-card.current')?.focus()
  })
}

async function browseEmojiRoot() {
  if (emojiBrowsing.value || emojiSaving.value || emojiLoading.value) return
  emojiBrowsing.value = true
  try {
    const data = await chooseFolder(null, emojiRootInput.value.trim())
    if (data?.path) emojiRootInput.value = data.path
  }catch (error) {
    emojiError.value = `文件夹没选到：${humanError(error)}`
  }finally {
    emojiBrowsing.value = false
  }
}

async function revealEmoji(item) {
  if (!item) return
  try {
    await revealEmojiStoryAsset(item.id)
  }catch (error) {
    ui.showToast(`文件没定位到：${humanError(error)}`)
  }
}
const emojiPageCount = computed(() => Math.max(1, Math.ceil((emojiLibrary.value.total || 0) / emojiPageSize)))
const browseItems = ref([])
const browseTotal = ref(0)
const browseLoading = ref(false)
const browseLoaded = ref(false)
const browseError = ref('')
const browseSearch = ref('')
const browseFavoriteOnly = ref(false)
const browseFacets = ref({ games: [], gameCharacters: {} })
// 每页 12 张：宽屏一行 6 张正好两行，1220 高窗口也不用列表内滚。
const browsePageSize = 12
const browsePage = ref(1)
const browsePageCount = computed(() => Math.max(1, Math.ceil((browseTotal.value || 0) / browsePageSize)))
// 背景 tab 是 game=背景 和 game=道具 两次查询拼起来的，分页时要按两边各自的总数拆 offset。
const browseSourceTotals = ref({ background: 0, prop: 0 })
const selectedWork = ref('')
const selectedRole = ref('')
let browseLoadSeq = 0

// 作品下拉只放真作品：背景/道具是伪作品名（见 utils/assets.js 文件头约定）。
const works = computed(() => (browseFacets.value.games || []).filter((game) => !isBackgroundGame(game)))
const roles = computed(() => (browseFacets.value.gameCharacters || {})[selectedWork.value] || [])

function applyBrowseFacets(data) {
  browseFacets.value = { games: data.games || [], gameCharacters: data.gameCharacters || {} }
}

function replaceBrowseItem(updated) {
  if (!updated) return
  browseItems.value = browseItems.value.map((item) => (item.id === updated.id ? updated : item))
  if (selectedLibrary.value?.id === updated.id) selectedLibrary.value = updated
}

function resetBrowsePage() {
  browseItems.value = []
  browseTotal.value = 0
  browsePage.value = 1
  browseLoaded.value = false
  browseSourceTotals.value = { background: 0, prop: 0 }
}

async function loadBrowseRows({ page = browsePage.value } = {}) {
  if (!isLibraryTab.value) return
  const seq = ++browseLoadSeq
  // 空库时没有作品可筛：不调列表，直接空态（game='' 不传过滤会把背景行也捞进来）。
  if (tab.value === 'sprite' && !selectedWork.value) {
    browseItems.value = []
    browseTotal.value = 0
    browseLoaded.value = true
    browsePage.value = 1
    browseLoading.value = false
    browseError.value = ''
    return
  }
  browseLoading.value = true
  browseError.value = ''
  try {
    const targetPage = Math.max(1, Math.min(Number(page) || 1, browsePageCount.value))
    const start = (targetPage - 1) * browsePageSize
    const params = {
      search: browseSearch.value,
      favorite: browseFavoriteOnly.value,
    }
    if (tab.value === 'sprite') {
      const data = await listLibraryItems({
        ...params,
        game: selectedWork.value,
        character: selectedRole.value,
        offset: start,
      })
      if (seq !== browseLoadSeq) return
      applyBrowseFacets(data)
      browseItems.value = (data.items || []).slice(0, browsePageSize)
      browseTotal.value = data.total ?? browseItems.value.length
      browsePage.value = targetPage
    }else {
      let bgTotal = browseSourceTotals.value.background
      let propTotal = browseSourceTotals.value.prop
      let bgItems = []
      let propItems = []
      if (!browseLoaded.value) {
        // 第一页一次读两边，拿到各自总数，后面翻页才能按总数拆 offset。
        const [bg, prop] = await Promise.all([
          listLibraryItems({ ...params, game: '背景', offset: 0 }),
          listLibraryItems({ ...params, game: '道具', offset: 0 }),
        ])
        if (seq !== browseLoadSeq) return
        applyBrowseFacets(bg)
        bgTotal = bg.total ?? (bg.items || []).length
        propTotal = prop.total ?? (prop.items || []).length
        browseSourceTotals.value = { background: bgTotal, prop: propTotal }
        bgItems = (bg.items || []).slice(0, browsePageSize)
        propItems = (prop.items || []).slice(0, Math.max(0, browsePageSize - bgItems.length))
      }else {
        const bgCount = Math.max(0, Math.min(browsePageSize, bgTotal - start))
        const propStart = Math.max(0, start - bgTotal)
        const propCount = Math.max(0, Math.min(browsePageSize - bgCount, propTotal - propStart))
        const requests = []
        if (bgCount > 0) {
          requests.push(
            listLibraryItems({ ...params, game: '背景', offset: start }).then((data) => {
              if (seq === browseLoadSeq) applyBrowseFacets(data)
              return (data.items || []).slice(0, bgCount)
            }),
          )
        }
        if (propCount > 0) {
          requests.push(
            listLibraryItems({ ...params, game: '道具', offset: propStart }).then((data) => (data.items || []).slice(0, propCount)),
          )
        }
        const [nextBg = [], nextProp = []] = await Promise.all(requests)
        if (seq !== browseLoadSeq) return
        bgItems = nextBg
        propItems = nextProp
      }
      browseItems.value = [...bgItems, ...propItems]
      browseTotal.value = bgTotal + propTotal
      browsePage.value = targetPage
    }
    browseLoaded.value = true
    // 翻页后预览里还留着上一页的选中项就清掉，避免预览和当前页对不上。
    if (selectedLibrary.value && !browseItems.value.some((item) => item.id === selectedLibrary.value.id)) {
      selectedLibrary.value = null
    }
    // 作品/角色被删光后自动回第一个，避免下拉框指着不存在的项。
    if (tab.value === 'sprite' && works.value.length && !works.value.includes(selectedWork.value)) {
      selectedWork.value = works.value[0]
      selectedRole.value = (browseFacets.value.gameCharacters[selectedWork.value] || [])[0] || ''
      resetBrowsePage()
      await loadBrowseRows({ page: 1 })
    }
  }catch (error) {
    if (seq === browseLoadSeq) browseError.value = `立绘库没连上：${humanError(error)}`
  }finally {
    if (seq === browseLoadSeq) browseLoading.value = false
  }
}

async function goBrowsePage(page) {
  if (browseLoading.value) return
  const next = Math.max(1, Math.min(Number(page) || 1, browsePageCount.value))
  if (next === browsePage.value) return
  browsePage.value = next
  scrollListTop()
  await loadBrowseRows({ page: next })
}

async function searchBrowse() {
  browseSearch.value = query.value.trim()
  selectedLibrary.value = null
  resetBrowsePage()
  scrollListTop()
  await loadBrowseRows({ page: 1 })
}

async function toggleBrowseFavoriteOnly() {
  browseFavoriteOnly.value = !browseFavoriteOnly.value
  selectedLibrary.value = null
  resetBrowsePage()
  scrollListTop()
  await loadBrowseRows({ page: 1 })
}

async function selectBrowseWork(work) {
  if (selectedWork.value === work) return
  selectedWork.value = work
  selectedRole.value = (browseFacets.value.gameCharacters[work] || [])[0] || ''
  selectedLibrary.value = null
  resetBrowsePage()
  scrollListTop()
  await loadBrowseRows({ page: 1 })
}

async function selectBrowseRole(role) {
  selectedRole.value = role
  selectedLibrary.value = null
  resetBrowsePage()
  scrollListTop()
  await loadBrowseRows({ page: 1 })
}

// 读作品/角色清单。keepSelection：从管理回到浏览时，原来选的作品和角色还在就接着看，
// 不用每次都跳回第一个作品。
async function loadBrowseFacets({ keepSelection = false } = {}) {
  try {
    resetBrowsePage()
    const keptWork = selectedWork.value
    const keptRole = selectedRole.value
    selectedWork.value = ''
    selectedRole.value = ''
    const data = await listLibraryItems({})
    applyBrowseFacets(data)
    if (works.value.length) {
      const work = keepSelection && works.value.includes(keptWork) ? keptWork : works.value[0]
      const roleList = browseFacets.value.gameCharacters[work] || []
      selectedWork.value = work
      selectedRole.value = keepSelection && roleList.includes(keptRole) ? keptRole : (roleList[0] || '')
      await loadBrowseRows({ page: 1 })
    }else await loadBrowseRows({ page: 1 })
  }catch (error) {
    browseError.value = `立绘库没连上：${humanError(error)}`
  }
}

// ---- BGM / 音效 ----
const files = ref({ bgm: [], sfx: [] })
const filesLoading = ref({ bgm: false, sfx: false })
const filesLoaded = ref({ bgm: false, sfx: false })
const filesError = ref({ bgm: '', sfx: '' })
const fileLoadSeq = { bgm: 0, sfx: 0 }
const audioFavoriteOnly = ref(false)
const selectedAudioKeys = ref([])
const audioBatchTags = ref('')
const audioNameDraft = ref('')
const audioTagDraft = ref('')
const audioBusy = ref(false)
const AUDIO_PAGE_SIZE = 12
const audioPage = ref(1)

const audioError = computed(() => filesError.value[tab.value] || '')
const audioLoading = computed(() => filesLoading.value[tab.value] || false)
const filteredAudio = computed(() => {
  if (tab.value !== 'bgm' && tab.value !== 'sfx') return []
  const searched = filterItems(files.value[tab.value], query.value)
  return audioFavoriteOnly.value ? searched.filter((item) => item.favorite) : searched
})
const audioPageCount = computed(() => Math.max(1, Math.ceil(filteredAudio.value.length / AUDIO_PAGE_SIZE)))
const visibleAudio = computed(() => {
  const page = Math.min(Math.max(audioPage.value, 1), audioPageCount.value)
  return filteredAudio.value.slice((page - 1) * AUDIO_PAGE_SIZE, page * AUDIO_PAGE_SIZE)
})
// BGM / 音效库所在的文件夹（后端随列表一起给），空态里“打开文件夹”用。
const audioRoot = ref({ bgm: '', sfx: '' })

// 预览栏里显示的那一段：必须是当前筛选结果里的。搜了个词把它筛掉了，预览跟着清空，
// 不挂着一段列表里已经没有的音频。
const currentAudio = computed(() => (
  filteredAudio.value.find((item) => item.key === selected.value?.key && item.kind === selected.value.kind) || null
))

function goAudioPage(page) {
  audioPage.value = Math.max(1, Math.min(Number(page) || 1, audioPageCount.value))
  scrollListTop()
}

async function openAudioFolder() {
  const folder = audioRoot.value[tab.value]
  if (!folder) return
  try {
    await openFolder(folder)
  }catch (error) {
    ui.showToast(`文件夹没打开：${humanError(error)}`)
  }
}

// 音频搜索和“只看收藏”是前端即时过滤，条件一变就回第1页。
watch([query, audioFavoriteOnly], () => {
  audioPage.value = 1
})

// ---- 表情包：和导出页共用 /api/emoji-story/list；只做浏览、收藏、换库 ----
async function loadEmojiAssets({ page = emojiPage.value, refresh = false } = {}) {
  if (emojiLoading.value || emojiSaving.value) return
  const nextSearch = query.value.trim()
  const searchChanged = nextSearch !== emojiAppliedSearch.value
  if (searchChanged) page = 1
  emojiAppliedSearch.value = nextSearch
  const targetPage = Math.max(1, Math.min(Number(page) || 1, emojiPageCount.value))
  const seq = ++emojiLoadSeq
  emojiLoading.value = true
  emojiError.value = ''
  try {
    const data = await listEmojiStoryAssets({
      offset: (targetPage - 1) * emojiPageSize,
      limit: emojiPageSize,
      search: emojiAppliedSearch.value,
      category: emojiCategory.value,
      favorite: emojiFavoriteOnly.value,
      refresh,
    })
    if (seq !== emojiLoadSeq) return
    emojiLibrary.value = data
    emojiAssets.value = data.items || []
    emojiPage.value = Math.min(targetPage, Math.max(1, Math.ceil((data.total || 0) / emojiPageSize)))
    emojiLoaded.value = true
    if (!emojiRootInput.value) emojiRootInput.value = data.root || ''
  }catch (error) {
    if (seq === emojiLoadSeq) emojiError.value = `表情包库读不到：${humanError(error)}`
  }finally {
    if (seq === emojiLoadSeq) emojiLoading.value = false
  }
}

function goEmojiPage(page) {
  const target = Math.max(1, Math.min(page, emojiPageCount.value))
  if (target === emojiPage.value || emojiLoading.value) return
  scrollListTop()
  loadEmojiAssets({ page: target })
}

function toggleEmojiFavoriteOnly() {
  emojiFavoriteOnly.value = !emojiFavoriteOnly.value
  loadEmojiAssets({ page: 1 })
}

async function saveEmojiRoot() {
  if (emojiSaving.value || emojiLoading.value || !emojiRootInput.value.trim()) return
  emojiSaving.value = true
  emojiLoadSeq += 1
  emojiLoading.value = false
  emojiError.value = ''
  let switched = false
  try {
    const data = await setEmojiStoryRoot(emojiRootInput.value.trim())
    emojiLibrary.value = data
    emojiAssets.value = []
    emojiAppliedSearch.value = ''
    emojiPage.value = 1
    // 先回到“正在读”，不然切库那一瞬间会闪一下“库里还没有图片”。
    emojiLoaded.value = false
    emojiRootInput.value = data.root || emojiRootInput.value
    emojiRootOpen.value = false
    switched = true
    ui.showToast(`表情包库已切换，共${data.total || 0}张`)
  }catch (error) {
    emojiError.value = humanError(error)
  }finally {
    emojiSaving.value = false
  }
  if (switched) await loadEmojiAssets({ page: 1 })
}

async function toggleEmojiFavorite(item) {
  if (!item || emojiFavId.value) return
  emojiFavId.value = item.id
  const dropsOut = emojiFavoriteOnly.value && item.favorite
  try {
    const updated = await favoriteEmojiStoryAsset(item.id, !item.favorite)
    item.favorite = updated.favorite
    // 收藏数按全库加减，不能拿这一页的 24 张去数。
    emojiLibrary.value = {
      ...emojiLibrary.value,
      favorites: Math.max(0, (emojiLibrary.value.favorites || 0) + (updated.favorite ? 1 : -1)),
    }
    // “只看收藏”里取消收藏，这张马上会从列表里消失，说一声免得以为点错了。
    if (dropsOut) ui.showToast('已取消收藏')
    if (emojiFavoriteOnly.value) await loadEmojiAssets()
  }catch (error) {
    emojiError.value = `收藏失败：${humanError(error)}`
  }finally {
    emojiFavId.value = ''
  }
}

async function openEmojiFolder() {
  const folder = emojiLibrary.value.root || emojiRootInput.value
  if (!folder) {
    emojiError.value = '表情包库路径还没读出来'
    return
  }
  try {
    await openFolder(folder)
  }catch (error) {
    emojiError.value = humanError(error)
  }
}

// tab 角标：立绘/背景是当前 tab 的库行数（没读出来就不写）；BGM/音效是本地条数。
function tabCount(tabId) {
  if (tabId === 'sprite' || tabId === 'background') {
    return tab.value === tabId && browseLoaded.value ? browseTotal.value : null
  }
  if (tabId === 'emoji') return emojiLoaded.value ? (emojiLibrary.value.allTotal ?? emojiLibrary.value.total ?? 0) : null
  if (filesError.value[tabId]) return null
  return filesLoaded.value[tabId] ? files.value[tabId].length : null
}

function selectFileItem(kind, item) {
  stopAudio()
  selected.value = { kind, ...item }
  audioNameDraft.value = item.displayName || ''
  audioTagDraft.value = (item.tags || []).join('，')
}

function formatSize(bytes) {
  if (!bytes && bytes !== 0) return ''
  if (bytes < 1024) return `${bytes}B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)}KB`
  return `${(bytes / 1024 / 1024).toFixed(1)}MB`
}

function toggleAudioPlay(item) {
  const audio = audioEl.value
  if (!audio) return
  if (playingPath.value === item.path) {
    audio.pause()
    playingPath.value = ''
    return
  }
  audio.src = assetMediaUrl(item.path, assetsRoot.value)
  audio.play().catch(() => {
    ui.showToast('这段音频播不出来，换一段试试')
  })
  playingPath.value = item.path
}

function stopAudio() {
  if (playingPath.value && audioEl.value) audioEl.value.pause()
  playingPath.value = ''
}

function switchTab(next) {
  if (tab.value === next) return
  tab.value = next
  selected.value = null
  selectedLibrary.value = null
  selectedEmoji.value = null
  query.value = ''
  browseSearch.value = ''
  selectedAudioKeys.value = []
  audioBatchTags.value = ''
  audioFavoriteOnly.value = false
  emojiFavoriteOnly.value = false
  emojiCategory.value = 'all'
  // 带着搜索词离开表情包 tab：输入框已经清了，回来时不能再按旧词筛着。
  if (emojiAppliedSearch.value) {
    emojiAppliedSearch.value = ''
    emojiPage.value = 1
    emojiLoaded.value = false
    emojiAssets.value = []
    emojiLibrary.value = {}
  }
  if (next === 'bgm' || next === 'sfx') {
    audioPage.value = 1
    audioFavoriteOnly.value = false
  }
  stopAudio()
  if (isLibraryTab.value) {
    resetBrowsePage()
    loadBrowseRows({ page: 1 })
  }
  else if (next === 'emoji') {
    if (!emojiLoaded.value) loadEmojiAssets()
  } else if (!filesLoaded.value[next]) loadFileKind(next)
}

async function loadFileKind(kind) {
  const seq = ++fileLoadSeq[kind]
  filesLoading.value[kind] = true
  filesError.value[kind] = ''
  try {
    const data = await listAssets(TAB_KIND[kind], assetsRoot.value)
    if (seq !== fileLoadSeq[kind]) return
    files.value[kind] = data.items || []
    audioRoot.value = { ...audioRoot.value, [kind]: data.root || '' }
    filesLoaded.value[kind] = true
  }catch (error) {
    // 库不在（目录不存在）是正常情况：记下来，页面显示空态，不挡其他 tab。
    if (seq === fileLoadSeq[kind]) filesError.value[kind] = emptyText(kind, error.message)
  }finally {
    if (seq === fileLoadSeq[kind]) filesLoading.value[kind] = false
  }
}

function applyAudioCard(kind, key, card) {
  if (!card) return
  let updated = null
  files.value[kind] = files.value[kind].map((item) => {
    if (item.key !== key) return item
    updated = {
      ...item,
      favorite: Boolean(card.favorite),
      tags: [...(card.tags || [])],
      displayName: card.displayName || '',
    }
    return updated
  })
  if (updated && selected.value?.key === key && selected.value?.kind === kind) {
    selected.value = { ...selected.value, ...updated }
  }
}

async function writeAudioCard(item, patch, successMessage) {
  if (!item || audioBusy.value) return
  const kind = item.kind || tab.value
  audioBusy.value = true
  try {
    const result = await updateAssetCard(kind, item.key, patch, assetsRoot.value)
    applyAudioCard(kind, item.key, result.card)
    if (successMessage) ui.showToast(successMessage)
  }catch (error) {
    ui.showToast(`音频信息没保存：${humanError(error)}`)
  }finally {
    audioBusy.value = false
  }
}

async function toggleAudioFavorite(item) {
  await writeAudioCard(item, { favorite: !item.favorite })
}

async function saveAudioDetails() {
  const item = currentAudio.value
  if (!item) return
  await writeAudioCard(item, {
    displayName: audioNameDraft.value.trim(),
    tags: parseTags(audioTagDraft.value),
  }, '音频信息已保存')
  if (selected.value?.key === item.key) {
    audioNameDraft.value = selected.value.displayName || ''
    audioTagDraft.value = (selected.value.tags || []).join('，')
  }
}

function toggleAudioSelection(key) {
  selectedAudioKeys.value = selectedAudioKeys.value.includes(key)
    ? selectedAudioKeys.value.filter((value) => value !== key)
    : [...selectedAudioKeys.value, key]
}

function selectAllAudio() {
  selectedAudioKeys.value = filteredAudio.value.map((item) => item.key)
}

function clearAudioSelection() {
  selectedAudioKeys.value = []
  audioBatchTags.value = ''
}

async function runAudioBatch(patch, label) {
  const kind = tab.value
  const keys = selectedAudioKeys.value.filter((key) => files.value[kind]?.some((item) => item.key === key))
  if (!keys.length || audioBusy.value) return
  audioBusy.value = true
  try {
    const result = await updateAssetBatch(kind, keys, patch, assetsRoot.value)
    for (const entry of result.cards || []) applyAudioCard(kind, entry.key, entry.card)
    ui.showToast(`${label}：已更新${result.count ?? keys.length}段音频`)
    clearAudioSelection()
  }catch (error) {
    ui.showToast(`${label}失败：${humanError(error)}`)
  }finally {
    audioBusy.value = false
  }
}

async function batchAddAudioTags() {
  const tags = parseTags(audioBatchTags.value)
  if (tags.length) await runAudioBatch({ addTags: tags }, '批量追加标签')
}

async function batchAudioFavorite(favorite) {
  await runAudioBatch({ favorite }, favorite ? '批量收藏' : '批量取消收藏')
}

// ---- 管理（R34）：旧版立绘库 + 素材包；浏览 tab 不动 ----
// MANAGE_VIEWS 是管理子视图：全部 / 收藏 / 回收站是旧版立绘库的三个过滤，素材包是 /api/packs。
const MANAGE_VIEWS = [
  { id: 'all', label: '全部' },
  { id: 'favorite', label: '收藏' },
  { id: 'trash', label: '回收站' },
  { id: 'packs', label: '素材包' },
  { id: 'maintenance', label: '维护' },
]

const manageMode = ref(deepLinkPacks)
const manageView = ref(deepLinkPacks ? 'packs' : 'all')
const manageLoaded = ref(false)
const packsLoaded = ref(false)

// 立绘管理列表（GET /api/library，每页取 12 条；total 是当前过滤下的总数）。
const libraryItems = ref([])
const libraryTotal = ref(0)
const manageLoading = ref(false)
const manageError = ref('')
const MANAGE_PAGE_SIZE = 12
const managePage = ref(1)
const managePageCount = computed(() => Math.max(1, Math.ceil((libraryTotal.value || 0) / MANAGE_PAGE_SIZE)))
let manageLoadSeq = 0
const selectedLibrary = ref(null)
const selectedIds = ref([])
// 勾选时记下那张的显示名和备注。批量收藏要整份写回 displayName/note，而勾选能跨页留着，
// 不在当前页的那几张从列表里找不到，不记下来就会被写成空的。
const selectedSnapshots = new Map()
const batchMessage = ref('')
const batchBusy = ref(false)
const batchDeleteArmed = ref(false)
const confirmDeleteId = ref('')
const deletingId = ref('')
const trashingId = ref('')
const restoringId = ref('')
const tagDraft = ref('')

// 素材包（GET /api/packs）。
const packs = ref([])
const packsLoading = ref(false)
const packsError = ref('')
let packsLoadSeq = 0
const selectedPack = ref(null)
const packMessage = ref('')
const confirmDeletePack = ref('')
const deletingPackName = ref('')
const rescanArmed = ref(false)
const rescanBusy = ref(false)

// 图片库维护：扫描结果只来自用户点击，清理永远需要第二次确认。
const orphanReport = ref(null)
const orphanBusy = ref(false)
const orphanError = ref('')
const orphanCleanArmed = ref(false)

// 图片导入（import-pick 选框 + import-commit 提交）。
const importPanel = ref(false)
const importPaths = ref([])
const importGame = ref('')
const importCharacter = ref('')
const importTags = ref('')
const importForce = ref(false)
const importBusy = ref(false)
const importPicking = ref(false)
const importError = ref('')
const importResults = ref(null)
const importDoneCleanly = computed(() =>
  Boolean(importResults.value && importResults.value.imported > 0 && !importResults.value.warning && !importResults.value.rejected),
)

// 素材包导入（/api/packs preview → copy/link）。
const packPanel = ref(false)
const packPath = ref('')
const packAnalysis = ref(null)
const packConfirmUpdate = ref(false)
const packBusy = ref(false)
const packError = ref('')
// 原生选框（选 zip / 选目录）开着的时候。
const packPicking = ref(false)

async function browsePackZip() {
  if (packBusy.value || packPicking.value) return
  packPicking.value = true
  packError.value = ''
  try {
    const data = await choosePackZip()
    if (data?.path) {
      packPath.value = data.path
      await previewPack()
    }
  }catch (error) {
    packError.value = `压缩包没选到：${humanError(error)}`
  }finally {
    packPicking.value = false
  }
}

async function browsePackDir() {
  if (packBusy.value || packPicking.value) return
  packPicking.value = true
  packError.value = ''
  try {
    const data = await chooseFolder(null, packPath.value.trim())
    if (data?.path) {
      packPath.value = data.path
      await previewPack()
    }
  }catch (error) {
    packError.value = `目录没选到：${humanError(error)}`
  }finally {
    packPicking.value = false
  }
}

const manageEmptyText = computed(() => {
  if (manageView.value === 'favorite') return '还没有收藏的立绘'
  if (manageView.value === 'trash') return '回收站是空的'
  return '立绘库是空的。点“导入图片”'
})

function manageViewCount(viewId) {
  // packs 是 ref，取长度要 .value：原来写成 packs.length（undefined），角标是个空壳。
  if (viewId === 'packs') return packsLoaded.value ? packs.value.length : null
  if (viewId === 'maintenance') return null
  if (viewId === manageView.value && manageLoaded.value) return libraryTotal.value
  return null
}

function resetManageSelection() {
  selectedIds.value = []
  selectedSnapshots.clear()
  selectedLibrary.value = null
  selectedPack.value = null
  batchMessage.value = ''
  batchDeleteArmed.value = false
  confirmDeleteId.value = ''
  tagDraft.value = ''
}

// “确认彻底删除”“确认永久清理”这类二次确认只当真几秒：过一会儿还亮着“确认…”，
// 下一次顺手一点就删了。到点自动退回第一下。
const armTimers = new Map()
const ARM_HOLD_MS = 6000

function disarmLater(key, reset) {
  clearTimeout(armTimers.get(key))
  armTimers.set(key, setTimeout(() => {
    armTimers.delete(key)
    reset()
  }, ARM_HOLD_MS))
}

async function toggleManageMode() {
  manageMode.value = !manageMode.value
  stopAudio()
  selected.value = null
  query.value = ''
  resetManageSelection()
  if (!manageMode.value) {
    // 回浏览时把刚才在管理里改过的东西（收藏/删行/导入/链接）读回来。
    // 进管理时输入框清空了，旧的搜索词不能再留在结果里筛着。
    browseSearch.value = ''
    if (isLibraryTab.value) {
      await loadBrowseFacets({ keepSelection: true })
    }else if (tab.value === 'emoji' && !emojiLoaded.value) {
      await loadEmojiAssets({ page: 1 })
    }
    return
  }
  // 进管理：表情包 tab 上带着的搜索词同样清掉，回来时重读。
  if (tab.value === 'emoji' && emojiAppliedSearch.value) {
    emojiAppliedSearch.value = ''
    emojiPage.value = 1
    emojiLoaded.value = false
  }
  if (manageView.value === 'packs') {
    await loadPacks()
  }else if (manageView.value !== 'maintenance') {
    managePage.value = 1
    libraryTotal.value = 0
    await loadLibraryItems({ page: 1 })
  }
}

async function switchManageView(next) {
  if (manageView.value === next) return
  manageView.value = next
  resetManageSelection()
  confirmDeletePack.value = ''
  rescanArmed.value = false
  packPanel.value = false
  packAnalysis.value = null
  orphanCleanArmed.value = false
  orphanError.value = ''
  managePage.value = 1
  libraryTotal.value = 0
  if (next === 'packs') {
    await loadPacks()
  }else if (next !== 'maintenance') {
    await loadLibraryItems({ page: 1 })
  }
}

async function loadLibraryItems({ page = managePage.value } = {}) {
  const seq = ++manageLoadSeq
  manageLoading.value = true
  manageError.value = ''
  try {
    const targetPage = Math.max(1, Math.min(Number(page) || 1, managePageCount.value))
    const data = await listLibraryItems({
      search: query.value.trim(),
      favorite: manageView.value === 'favorite',
      trash: manageView.value === 'trash',
      offset: (targetPage - 1) * MANAGE_PAGE_SIZE,
    })
    if (seq !== manageLoadSeq) return
    libraryItems.value = (data.items || []).slice(0, MANAGE_PAGE_SIZE)
    libraryTotal.value = data.total ?? libraryItems.value.length
    managePage.value = targetPage
    manageLoaded.value = true
    // 导入面板里作品/角色的下拉建议从没加过滤的列表里来，不用再多读一次。
    if (data.games && !query.value.trim() && manageView.value === 'all') applyBrowseFacets(data)
    if (selectedLibrary.value && !libraryItems.value.some((item) => item.id === selectedLibrary.value.id)) {
      selectedLibrary.value = null
    }
  }catch (error) {
    if (seq === manageLoadSeq) manageError.value = `立绘库没读出来：${humanError(error)}`
  }finally {
    if (seq === manageLoadSeq) manageLoading.value = false
  }
}

async function goManagePage(page) {
  if (manageLoading.value) return
  const next = Math.max(1, Math.min(Number(page) || 1, managePageCount.value))
  if (next === managePage.value) return
  managePage.value = next
  scrollListTop()
  await loadLibraryItems({ page: next })
}

async function searchLibrary() {
  // 搜索不动勾选：勾着的可能是别的页上的，搜完还要接着批量操作。
  selectedLibrary.value = null
  confirmDeleteId.value = ''
  managePage.value = 1
  libraryTotal.value = 0
  scrollListTop()
  await loadLibraryItems({ page: 1 })
}

async function scanOrphans() {
  if (orphanBusy.value) return
  orphanBusy.value = true
  orphanError.value = ''
  orphanCleanArmed.value = false
  try {
    orphanReport.value = await scanLibraryOrphans()
  }catch (error) {
    orphanError.value = `扫描失败：${humanError(error)}`
  }finally {
    orphanBusy.value = false
  }
}

async function cleanOrphans(event) {
  if (event?.detail > 1) return
  if (!orphanReport.value?.total || orphanBusy.value) return
  if (!orphanCleanArmed.value) {
    orphanCleanArmed.value = true
    disarmLater('orphan', () => {
      orphanCleanArmed.value = false
    })
    return
  }
  orphanBusy.value = true
  orphanError.value = ''
  try {
    const result = await cleanLibraryOrphans()
    ui.showToast(`已清理${result.removed}个未入库文件，释放${formatSize(result.bytes)}`)
    orphanReport.value = await scanLibraryOrphans()
  }catch (error) {
    orphanError.value = `清理失败：${humanError(error)}`
  }finally {
    orphanBusy.value = false
    orphanCleanArmed.value = false
  }
}

function selectLibraryItem(item) {
  selectedLibrary.value = item
  selected.value = null
  tagDraft.value = (item.tags || []).join('，')
  confirmDeleteId.value = ''
}

function toggleSelect(id) {
  batchDeleteArmed.value = false
  if (selectedIds.value.includes(id)) {
    selectedIds.value = selectedIds.value.filter((x) => x !== id)
    selectedSnapshots.delete(id)
  }else {
    selectedIds.value = [...selectedIds.value, id]
    const item = findLibraryItem(id)
    if (item) selectedSnapshots.set(id, item)
  }
}

function selectAllLoaded() {
  batchDeleteArmed.value = false
  selectedIds.value = libraryItems.value.map((item) => item.id)
  for (const item of libraryItems.value) selectedSnapshots.set(item.id, item)
}

function clearSelection() {
  selectedIds.value = []
  selectedSnapshots.clear()
  batchDeleteArmed.value = false
}

// 优先用当前页上的那张（最新的），翻走了的用勾选时记下的那份。
function findLibraryItem(id) {
  return libraryItems.value.find((item) => item.id === id) || selectedSnapshots.get(id)
}

function replaceLibraryItem(updated) {
  if (!updated) return
  libraryItems.value = libraryItems.value.map((item) => (item.id === updated.id ? updated : item))
  if (selectedSnapshots.has(updated.id)) selectedSnapshots.set(updated.id, updated)
  if (selectedLibrary.value?.id === updated.id) {
    selectedLibrary.value = updated
    tagDraft.value = (updated.tags || []).join('，')
  }
}

// update 整份写回 displayName/note/favorite：只改一项也要把现有的三项都带上，
// 否则后端会把没传的 displayName/note 清空；tags 不传则保留。
// 浏览和管理的收藏/回收站是同一套：改完两边列表都同步，
// 只看收藏视图里取消收藏后，这张就不属于这个视图了，刷新列表。
async function refreshActiveLibraryList() {
  if (manageMode.value) await loadLibraryItems()
  else await loadBrowseRows()
}

async function toggleFavorite(item) {
  try {
    const updated = await updateLibraryItem(item.id, {
      displayName: item.displayName || '',
      note: item.note || '',
      favorite: !item.favorite,
    })
    replaceLibraryItem(updated)
    replaceBrowseItem(updated)
    if (manageMode.value && manageView.value === 'favorite' && !updated.favorite) await loadLibraryItems()
    if (!manageMode.value && browseFavoriteOnly.value && !updated.favorite) await loadBrowseRows()
  }catch (error) {
    ui.showToast(`收藏没改成：${humanError(error)}`)
  }
}

function parseTags(text) {
  return String(text || '')
    .split(/[,，]/)
    .map((part) => part.trim())
    .filter(Boolean)
}

async function saveTags() {
  const item = selectedLibrary.value
  if (!item) return
  try {
    const updated = await updateLibraryItem(item.id, {
      displayName: item.displayName || '',
      note: item.note || '',
      favorite: item.favorite,
      tags: parseTags(tagDraft.value),
    })
    replaceLibraryItem(updated)
    ui.showToast('标签已保存')
  }catch (error) {
    ui.showToast(`标签没存上：${humanError(error)}`)
  }
}

async function trashOne(item) {
  if (trashingId.value) return
  trashingId.value = item.id
  try {
    await trashLibraryItem(item.id)
    if (selectedLibrary.value?.id === item.id) selectedLibrary.value = null
    await refreshActiveLibraryList()
    ui.showToast('已移入回收站')
  }catch (error) {
    ui.showToast(`移入回收站失败：${humanError(error)}`)
  }finally {
    trashingId.value = ''
  }
}

async function restoreOne(item) {
  if (restoringId.value) return
  restoringId.value = item.id
  try {
    const updated = await restoreLibraryItem(item.id)
    replaceLibraryItem(updated)
    if (selectedLibrary.value?.id === item.id) selectedLibrary.value = null
    await refreshActiveLibraryList()
    ui.showToast('已恢复')
  }catch (error) {
    ui.showToast(`恢复失败：${humanError(error)}`)
  }finally {
    restoringId.value = ''
  }
}

async function deleteOne(item, event) {
  if (event?.detail > 1) return
  if (deletingId.value) return
  if (confirmDeleteId.value !== item.id) {
    confirmDeleteId.value = item.id
    disarmLater('deleteOne', () => {
      if (confirmDeleteId.value === item.id) confirmDeleteId.value = ''
    })
    return
  }
  confirmDeleteId.value = ''
  deletingId.value = item.id
  try {
    await deleteLibraryItem(item.id)
    if (selectedLibrary.value?.id === item.id) selectedLibrary.value = null
    await refreshActiveLibraryList()
    ui.showToast('已彻底删除')
  }catch (error) {
    ui.showToast(`删除失败：${humanError(error)}`)
  }finally {
    deletingId.value = ''
  }
}

async function revealSelected() {
  const item = selectedLibrary.value
  if (!item) return
  try {
    await revealLibraryItem(item.id)
    ui.showToast('已在文件夹中选中这张立绘')
  }catch (error) {
    ui.showToast(error.message)
  }
}

// 批量操作是逐项调单条接口：/api/library/batch-save 是批量入库新合成的立绘，
// 不是批量改元数据。逐项跑完再汇总成功/失败数，失败的显示后端原文。
async function runBatch(label, action) {
  if (!selectedIds.value.length || batchBusy.value) return
  batchBusy.value = true
  batchMessage.value = ''
  batchDeleteArmed.value = false
  let ok = 0
  const failures = []
  for (const id of [...selectedIds.value]) {
    try {
      await action(findLibraryItem(id), id)
      ok += 1
    }catch (error) {
      failures.push(error.message)
    }
  }
  batchBusy.value = false
  batchMessage.value =
    `${label}：成功${ok}张` + (failures.length ? `，失败${failures.length}张：${failures[0]}` : '')
  selectedIds.value = []
  selectedSnapshots.clear()
  await loadLibraryItems()
}

async function batchFavorite(favorite) {
  await runBatch(favorite ? '批量收藏' : '批量取消收藏', (item, id) =>
    updateLibraryItem(id, {
      displayName: item?.displayName || '',
      note: item?.note || '',
      favorite,
    }),
  )
}

async function batchTrash() {
  await runBatch('批量移入回收站', (_item, id) => trashLibraryItem(id))
}

async function batchRestore() {
  await runBatch('批量恢复', (_item, id) => restoreLibraryItem(id))
}

async function batchDelete(event) {
  if (event?.detail > 1) return
  if (!batchDeleteArmed.value) {
    batchDeleteArmed.value = true
    disarmLater('batchDelete', () => {
      batchDeleteArmed.value = false
    })
    return
  }
  await runBatch('批量彻底删除', (_item, id) => deleteLibraryItem(id))
}

// ---- 图片导入 / 链接导入 ----
const importLinkMode = ref(false)
// 作品名和角色名后端都必填：没填就不让点确认，省得发出去吃一个 400。
const importReady = computed(() => Boolean(importGame.value.trim() && importCharacter.value.trim()))
// 角色建议：填了作品就只给这部作品的角色，没填就给全部。
const importCharacterOptions = computed(() => {
  const game = importGame.value.trim()
  const table = browseFacets.value.gameCharacters || {}
  if (game && table[game]) return table[game]
  return [...new Set(Object.values(table).flat())]
})

// 浏览的空态里点“导入图片”：先切到管理，再弹选图框。
async function importFromBrowse() {
  if (manageMode.value) {
    void pickImages()
    return
  }
  await toggleManageMode()
  if (manageMode.value) await pickImages()
}

async function pickImages(options = {}) {
  if (importPicking.value || importBusy.value) return
  // 上次链接导入失败/取消后，再点“导入图片”不能还停在链接模式。
  importLinkMode.value = options?.linkMode === true
  importPicking.value = true
  importError.value = ''
  importResults.value = null
  try {
    const data = await pickImportImages()
    const paths = data.paths || []
    if (!paths.length) {
      ui.showToast('没有选到图片')
      return
    }
    importPaths.value = paths
    importPanel.value = true
  }catch (error) {
    importError.value = humanError(error)
    importPanel.value = true
  } finally {
    importPicking.value = false
  }
}

async function pickLinkImages() {
  if (importPicking.value || importBusy.value) return
  await pickImages({ linkMode: true })
}

function closeImportPanel() {
  importPanel.value = false
  importPaths.value = []
  importResults.value = null
  importError.value = ''
  importLinkMode.value = false
}

function importStatusText(status) {
  if (status === 'imported') return '已导入'
  if (status === 'linked') return '已链接'
  if (status === 'duplicate') return '重复，已跳过'
  if (status === 'warning') return '有警告，未导入'
  return '已拒绝'
}

// 导入和链接导入共用这块面板：链接只记路径不复制文件，
// body/face 不填时后端按 manual/文件主名记。
async function commitImport() {
  if (importBusy.value) return
  importBusy.value = true
  importError.value = ''
  try {
    const payload = {
      paths: importPaths.value,
      character: importCharacter.value,
      game: importGame.value,
      tags: parseTags(importTags.value),
      force: importForce.value,
    }
    const summary = importLinkMode.value
      ? await linkLibraryImport(payload)
      : await commitLibraryImport(payload)
    importResults.value = { ...summary, imported: summary.imported ?? summary.linked ?? 0 }
    if (importResults.value.imported) await loadLibraryItems()
    if (importDoneCleanly.value) ui.showToast(`${importLinkMode.value ? '已链接' : '已导入'}${importResults.value.imported}张`)
  }catch (error) {
    // 作品名/角色名没填时后端直接 400，原文显示在面板里。
    importError.value = humanError(error)
  }finally {
    importBusy.value = false
  }
}

async function retryForceImport(name) {
  if (importBusy.value) return
  const paths = importPaths.value.filter((p) => p.split(/[\\/]/).pop() === name)
  if (!paths.length) return
  importBusy.value = true
  importError.value = ''
  try {
    const payload = {
      paths,
      character: importCharacter.value,
      game: importGame.value,
      tags: parseTags(importTags.value),
      force: true,
    }
    const summary = importLinkMode.value
      ? await linkLibraryImport(payload)
      : await commitLibraryImport(payload)
    importResults.value = { ...summary, imported: summary.imported ?? summary.linked ?? 0 }
    if (importResults.value.imported) await loadLibraryItems()
    if (importDoneCleanly.value) ui.showToast(`${importLinkMode.value ? '已链接' : '已导入'}${importResults.value.imported}张`)
  }catch (error) {
    importError.value = humanError(error)
  }finally {
    importBusy.value = false
  }
}

// ---- 发现新素材（方案 B 二期）：forge 目录当发现源，链接进立绘库 ----
// group = { id, game, character, files: [{ path, name, size, mtime, game, character,
//   body, face, checked }] }；作品/角色在组头能改（推导不出的留空让用户补）。
const discoverOpen = ref(false)
const discoverLoading = ref(false)
const discoverError = ref('')
const discoverGroups = ref([])
const discoverTruncated = ref(false)
const discoverUnavailable = ref([])
const discoverBusy = ref(false)
const discoverProgress = ref({ done: 0, total: 0 })
const discoverResults = ref(null)

const discoverCheckedCount = computed(() =>
  discoverGroups.value.reduce((n, group) => n + group.files.filter((f) => f.checked).length, 0),
)

function groupAllChecked(group) {
  return group.files.length > 0 && group.files.every((f) => f.checked)
}

function toggleDiscoverGroup(group, checked) {
  for (const file of group.files) file.checked = checked
}

async function openDiscover() {
  if (discoverLoading.value) return
  discoverOpen.value = true
  discoverLoading.value = true
  discoverError.value = ''
  discoverResults.value = null
  discoverGroups.value = []
  discoverTruncated.value = false
  discoverUnavailable.value = []
  try {
    const data = await discoverLibrary({})
    const roots = classifyDiscoverRoots(data.roots || [])
    const groups = new Map()
    for (const candidate of data.candidates || []) {
      const fields = deriveLinkFields(candidate.path, roots)
      const key = `${fields.game}\n${fields.character}`
      if (!groups.has(key)) {
        groups.set(key, { id: groups.size, game: fields.game, character: fields.character, files: [] })
      }
      groups.get(key).files.push({ ...candidate, ...fields, checked: true })
    }
    discoverGroups.value = [...groups.values()]
    discoverTruncated.value = !!data.truncated
    discoverUnavailable.value = data.unavailable || []
  }catch (error) {
    discoverError.value = `发现失败：${humanError(error)}`
  }finally {
    discoverLoading.value = false
  }
}

// 按 (game, character, body, face) 分组，一组调一次 link-import；
// body/face 是整批共用的，逐文件指定要按文件调一次。
async function linkDiscovered() {
  const selected = discoverGroups.value.flatMap((group) =>
    group.files.filter((f) => f.checked).map((f) => ({ ...f, game: group.game, character: group.character })),
  )
  if (!selected.length || discoverBusy.value) return
  const batches = new Map()
  for (const file of selected) {
    const key = [file.game, file.character, file.body, file.face].join('\n')
    if (!batches.has(key)) {
      batches.set(key, { game: file.game, character: file.character, body: file.body, face: file.face, paths: [] })
    }
    batches.get(key).paths.push(file.path)
  }
  discoverBusy.value = true
  discoverProgress.value = { done: 0, total: selected.length }
  const results = []
  let linked = 0
  let duplicate = 0
  let warning = 0
  let rejected = 0
  const byName = new Map(selected.map((f) => [f.name, f]))
  const tally = (result) => {
    results.push(result)
    if (result.status === 'linked') linked += 1
    else if (result.status === 'duplicate') duplicate += 1
    else if (result.status === 'warning') warning += 1
    else rejected += 1
  }
  for (const batch of batches.values()) {
    if (!batch.game || !batch.character) {
      // 作品/角色没填的组不调接口：直接记拒绝，让用户在组头补好再链。
      for (const path of batch.paths) {
        const file = byName.get(path.split(/[\\/]/).pop())
        tally({
          name: file?.name || path.split(/[\\/]/).pop(),
          status: 'rejected',
          reason: '作品名和角色名没填',
        })
      }
      discoverProgress.value = { done: results.length, total: selected.length }
      continue
    }
    try {
      const summary = await linkLibraryImport({
        paths: batch.paths,
        character: batch.character,
        game: batch.game,
        body: batch.body,
        face: batch.face,
        tags: [],
        force: false,
      })
      for (const result of summary.results || []) {
        // 强制重试要原路径和组/表情，从选中的文件里补上。
        const file = byName.get(result.name)
        tally({ ...result, path: file?.path, body: file?.body, face: file?.face })
      }
    }catch (error) {
      for (const path of batch.paths) {
        tally({ name: path.split(/[\\/]/).pop(), status: 'rejected', reason: error.message })
      }
    }
    discoverProgress.value = { done: results.length, total: selected.length }
  }
  discoverBusy.value = false
  discoverResults.value = { linked, duplicate, warning, rejected, results }
  if (linked) await loadBrowseRows()
}

// 警告的单张强制链接：仍要链接 = force=true 再调一次同一张。
async function retryForceLink(result) {
  if (!result.path || discoverBusy.value) return
  discoverBusy.value = true
  try {
    const summary = await linkLibraryImport({
      paths: [result.path],
      character: result.character,
      game: result.game,
      body: result.body,
      face: result.face,
      tags: [],
      force: true,
    })
    const updated = (summary.results || [])[0]
    if (updated) {
      result.status = updated.status
      result.reason = updated.reason
      if (updated.status === 'linked') {
        discoverResults.value.linked += 1
        discoverResults.value.warning -= 1
        await loadBrowseRows()
      }
    }
  }catch (error) {
    result.reason = humanError(error)
  }finally {
    discoverBusy.value = false
  }
}

// ---- 失联修复：原文件挪走后，在预览里重新定位到新位置 ----
// 只对链接行有效（自有行没有 external_path，不用定位）；
// 定位成功后行 id、标签、收藏都不变。
const relocateBusy = ref(false)

async function relocateSelected() {
  const item = selectedLibrary.value
  if (!item || relocateBusy.value || importPicking.value) return
  relocateBusy.value = true
  importPicking.value = true
  try {
    const data = await pickImportImages()
    const paths = data.paths || []
    if (!paths.length) {
      ui.showToast('没有选到图片')
      return
    }
    const updated = await relocateLibraryItem(item.id, paths[0])
    replaceLibraryItem(updated)
    replaceBrowseItem(updated)
    ui.showToast('已重新定位到新位置')
  }catch (error) {
    ui.showToast(`重新定位失败：${humanError(error)}`)
  }finally {
    importPicking.value = false
    relocateBusy.value = false
  }
}

// ---- 素材包 ----
async function loadPacks() {
  const seq = ++packsLoadSeq
  packsLoading.value = true
  packsError.value = ''
  try {
    const data = await listPacks()
    if (seq !== packsLoadSeq) return
    packs.value = data.packs || []
    packsLoaded.value = true
  }catch (error) {
    if (seq === packsLoadSeq) packsError.value = `素材包没读出来：${humanError(error)}`
  }finally {
    if (seq === packsLoadSeq) packsLoading.value = false
  }
}

function selectPack(pack) {
  selectedPack.value = pack
  confirmDeletePack.value = ''
}

function openPackImport() {
  packPanel.value = true
  packAnalysis.value = null
  packError.value = ''
  packConfirmUpdate.value = false
}

function closePackPanel() {
  packPanel.value = false
  packAnalysis.value = null
  packError.value = ''
}

async function previewPack() {
  if (packBusy.value) return
  packBusy.value = true
  packError.value = ''
  packAnalysis.value = null
  try {
    const analysis = await packAction({ action: 'preview', path: packPath.value.trim() })
    packAnalysis.value = analysis
    if (!analysis.ok && !analysis.errors?.length) {
      packError.value = '这个路径看不出是素材包，换个zip或目录试试'
    }
  }catch (error) {
    packError.value = humanError(error)
  }finally {
    packBusy.value = false
  }
}

async function importPack(action) {
  if (packBusy.value) return
  if (!packAnalysis.value?.ok) return
  if (packAnalysis.value.existing && !packConfirmUpdate.value) {
    packError.value = '同名包已经装过了，勾“确认覆盖”再导入'
    return
  }
  packBusy.value = true
  packError.value = ''
  try {
    await packAction({
      action,
      path: packPath.value.trim(),
      confirmUpdate: packConfirmUpdate.value,
    })
    packMessage.value = '已导入，重启程序后生效'
    closePackPanel()
    await loadPacks()
  }catch (error) {
    packError.value = humanError(error)
  }finally {
    packBusy.value = false
  }
}

async function removePackLink(pack) {
  if (packBusy.value) return
  packBusy.value = true
  try {
    await packAction({ action: 'remove-link', name: pack.name })
    packMessage.value = `已移除“${pack.name}”的链接，文件还在原地`
    if (selectedPack.value?.name === pack.name) selectedPack.value = null
    await loadPacks()
  }catch (error) {
    ui.showToast(`移除链接失败：${humanError(error)}`)
  }finally {
    packBusy.value = false
  }
}

async function requestDeletePack(pack, event) {
  if (event?.detail > 1) return
  if (packBusy.value) return
  if (confirmDeletePack.value !== pack.name) {
    confirmDeletePack.value = pack.name
    disarmLater('packDelete', () => {
      if (confirmDeletePack.value === pack.name) confirmDeletePack.value = ''
    })
    return
  }
  confirmDeletePack.value = ''
  packBusy.value = true
  deletingPackName.value = pack.name
  try {
    await packAction({ action: 'delete', name: pack.name })
    packMessage.value = `已删除“${pack.name}”，重启程序后生效`
    if (selectedPack.value?.name === pack.name) selectedPack.value = null
    await loadPacks()
  }catch (error) {
    ui.showToast(`删除失败：${humanError(error)}`)
  }finally {
    deletingPackName.value = ''
    packBusy.value = false
  }
}

async function requestRescan(event) {
  if (event?.detail > 1) return
  if (packBusy.value || rescanBusy.value) return
  if (!rescanArmed.value) {
    rescanArmed.value = true
    disarmLater('rescan', () => {
      rescanArmed.value = false
    })
    return
  }
  rescanArmed.value = false
  rescanBusy.value = true
  try {
    await rescanLibrary()
    ui.showToast('已清除缓存，程序正在重启')
  }catch (error) {
    ui.showToast(`重新扫描失败：${humanError(error)}`)
  }finally {
    rescanBusy.value = false
  }
}

onMounted(async () => {
  // 只读当前 tab 需要的数据：大库下不再一进页面就把 BGM、音效、表情包全扫一遍。
  if (!manageMode.value && isLibraryTab.value) await loadBrowseFacets()
  if (!manageMode.value && tab.value === 'emoji') await loadEmojiAssets()
  if (!manageMode.value && (tab.value === 'bgm' || tab.value === 'sfx')) await loadFileKind(tab.value)
  // R39：深链直接落在「管理 → 素材包」时把包列表读出来，
  // 否则用户看到的是一张没有数据的素材包视图（loadPacks 平时由 toggleManageMode 触发）。
  if (manageMode.value && manageView.value === 'packs') await loadPacks()
})
</script>

<style scoped>
/* 三栏内滚（列表列 / 预览列各自滚），页面本身不滚。R35：留白走统一节奏，
   并给整页一个行宽上限，宽屏上不再一路铺到窗口右沿。 */
.assets-pane {
  display: flex;
  flex-direction: column;
  gap: 12px;
  min-height: 0;
  flex: 1;
  width: 100%;
  max-width: var(--page-max);
  margin: 0 auto;
  padding: var(--pad-page-y) var(--pad-page-x) var(--pad-page-y);
  overflow: hidden;
}

.toolbar {
  display: flex;
  flex-direction: column;
  align-items: stretch;
  gap: 12px;
  flex-shrink: 0;
}

.toolbar-main,
.filter-row {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
  min-width: 0;
}

.toolbar-main .tabs {
  width: auto;
  flex: 1 1 auto;
  min-width: 0;
}

/* 搜索框和“搜索”按钮是一组：窄窗换行时整组一起走，
   按钮不会一个人掉到下一行最左（768 宽实测过）。 */
.search-group {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
  max-width: 100%;
  margin-left: auto;
}

/* 输入框 + 右侧的清空键是一体：浏览器自带的那个小叉样式不跟主题，关掉换成自己的。 */
.search-box {
  position: relative;
  display: flex;
  align-items: center;
  flex: 0 1 320px;
  width: 320px;
  max-width: 100%;
  min-width: 180px;
}

/*提高搜索框对比度:更深内凹底+更亮冰蓝描边,一眼能从背景里分出来*/
.search-box :deep(.n-input) {
  background-color: #060e1a;
  --n-color: #060e1a;
  --n-color-focus: #071222;
  --n-border: 1px solid rgba(105, 184, 239, 0.42);
  --n-border-hover: 1px solid rgba(143, 200, 245, 0.68);
  --n-border-focus: 1px solid #8fc8f5;
  --n-placeholder-color: rgba(164, 202, 235, 0.72);
}

.filter-field {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  flex-shrink: 0;
  white-space: nowrap;
}

.search-box .n-input {
  flex: 1;
  min-width: 0;
}

.search-clear {
  color: var(--muted);
}

.search-clear :deep(.app-icon) {
  width: 14px;
  height: 14px;
}

/* 翻页、换筛选时旧内容留在原地变淡，等新内容到了再换，列表不会塌成一行“正在读”。 */
.refreshing {
  opacity: 0.55;
  pointer-events: none;
  transition: opacity var(--dur-fast) var(--ease);
}

/* 空态：一句现状 + 一个能点的去处，不让人对着一句“点xxx”自己找按钮。 */
.empty-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 12px;
  padding: 36px 12px;
  text-align: center;
}

.empty-state .empty-note {
  margin: 0;
}

.empty-actions {
  display: flex;
  flex-wrap: wrap;
  justify-content: center;
  gap: 8px;
}

.content {
  display: flex;
  gap: 16px;
  min-height: 0;
  flex: 1;
}

.list-col {
  flex: 1;
  min-width: 0;
  overflow-y: auto;
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.preview-col {
  width: 300px;
  flex-shrink: 0;
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  background: var(--surface);
  padding: 12px;
  overflow-y: auto;
  align-self: flex-start;
  max-height: 100%;
}

.preview-img {
  display: block;
  width: 100%;
  /* 高立绘整张完整显示在面板里：按比例缩，不撑出滚动；40vh 让图加标签仍能塞进预览栏。 */
  max-height: min(40vh, 420px);
  object-fit: contain;
  margin: 0 auto;
  border-radius: var(--radius-md);
  background: var(--surface-2);
}

.preview-title {
  margin: 8px 0 4px;
  font-weight: 600;
  word-break: break-all;
}

/* 筛选（作品 / 角色两个下拉框）和 tabs 在顶栏同一行：tabs 靠左，筛选靠右；
   窄屏时 .toolbar 本来就能换行，筛选会整组掉到下一行，不溢出。 */
.filters {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-left: 0;
  flex-wrap: wrap;
}

.filters .n-select {
  min-width: 120px;
  max-width: 220px;
}

.field-label {
  color: var(--muted);
  font-size: var(--fs-body-sm);
  flex-shrink: 0;
}

.asset-grid {
  display: grid;
  /* 宽屏一行 6 个（原来 auto-fill 一行 9 个太挤）；四个 tab 共用同一套网格。 */
  grid-template-columns: repeat(6, minmax(0, 1fr));
  gap: 8px;
}

.asset-item {
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: 6px;
  border-radius: var(--radius-md);
  border: 1px solid var(--border);
  background: var(--surface);
  color: var(--text);
  font-family: inherit;
  font-size: var(--fs-body-sm);
  cursor: pointer;
  text-align: left;
  min-width: 0;
}

.asset-item:hover {
  border-color: var(--accent);
}

.asset-item.current {
  border-color: var(--accent);
  background: var(--accent-soft);
}

.asset-item img {
  width: 100%;
  aspect-ratio: 4 / 3;
  object-fit: contain;
  border-radius: var(--radius-sm);
  background: var(--surface-2);
}

.asset-item span {
  min-width: 0;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
  text-overflow: ellipsis;
  word-break: break-all;
}

/* 音频卡：音符图标占位，试听按钮放卡底。 */
.audio-card {
  cursor: pointer;
}

/* 音频名字长（“适合视频开头单人独白_舒缓”），一行 6 个会截得只剩几个字。
   宽屏一行 4 个；图标块也不再撑满一张图的位子，把高度让给名字。 */
.audio-grid {
  grid-template-columns: repeat(4, minmax(0, 1fr));
}

.audio-grid .audio-icon {
  aspect-ratio: auto;
  height: 52px;
}

.audio-grid .audio-icon :deep(.app-icon) {
  width: 22px;
  height: 22px;
}

.audio-icon {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 100%;
  aspect-ratio: 4 / 3;
  border-radius: var(--radius-sm);
  background: var(--surface-2);
  color: var(--accent);
}

.audio-icon :deep(.app-icon) {
  width: 26px;
  height: 26px;
}

.audio-meta {
  color: var(--muted);
  font-size: var(--fs-body-sm);
}

.audio-play {
  align-self: flex-start;
}

.audio-card-actions {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 4px;
  margin-top: auto;
}

.audio-card-actions .manage-star {
  min-width: 32px;
  justify-content: center;
}

.audio-batch-bar {
  position: sticky;
  top: 0;
  z-index: 2;
  padding: 8px;
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  background: var(--surface-2);
}

.audio-batch-bar .manage-input {
  flex: 1 1 180px;
}

.audio-editor {
  display: flex;
  flex-direction: column;
  align-items: stretch;
  gap: 7px;
  margin: 12px 0;
  padding-top: 12px;
  border-top: 1px solid var(--border);
}

.audio-editor .manage-input {
  width: 100%;
  min-width: 0;
  box-sizing: border-box;
}

.audio-editor .n-button {
  align-self: flex-start;
  margin-top: 4px;
}

.maintenance-summary {
  font-weight: 600;
}

.orphan-preview {
  padding: 8px 10px;
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  background: var(--surface-2);
}

.orphan-preview .hint {
  margin: 0 0 4px;
  word-break: break-all;
}

/* 窄窗（≤1180px，项目已有断点惯例）：一行 4 个；更窄（≤720px）一行 3 个。 */
@media (max-width: 1180px) {
  .asset-grid {
    grid-template-columns: repeat(4, minmax(0, 1fr));
  }

  .audio-grid {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }
}

@media (max-width: 720px) {
  .asset-grid {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }

  .audio-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .toolbar-main .tabs {
    order: 3;
    width: 100%;
  }

  .search-group {
    flex: 1 1 auto;
  }

  .filter-row .search-box {
    flex: 1 1 220px;
  }

  .content {
    flex-direction: column;
    overflow-y: auto;
  }

  .list-col {
    flex: none;
    overflow: visible;
  }

  .preview-col {
    width: 100%;
    max-height: none;
  }
}

@media (max-width: 480px) {
  .asset-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .search-group {
    flex-wrap: wrap;
  }

  .filter-row .search-box {
    flex-basis: 100%;
    min-width: 0;
  }
  .filters .n-select {
    flex: 1;
    min-width: 0;
    max-width: none;
  }
}

/* 浏览工具：只看收藏 + 发现新素材，和筛选同一行（顶栏本来就能换行）。 */
.browse-tools {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-shrink: 0;
}

.browse-tools .n-button.active {
  border-color: var(--accent);
  background: var(--accent-soft);
  color: var(--accent);
}

/* 表情包 tab：库头 + 分类 + 小图墙；库路径那行点“更换库”才出现。 */
.emoji-library-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 8px 12px;
}

/* 标题不折行（768 宽时会被三个按钮挤成“表情包素 / 材库”），挤不下让按钮整组换行。 */
.emoji-library-head h3 {
  flex-shrink: 0;
  white-space: nowrap;
  margin: 0;
  font-size: var(--fs-body);
  font-weight: 600;
}

.emoji-library-actions {
  display: flex;
  gap: 6px;
  flex-shrink: 0;
}

.emoji-library-tools {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.emoji-root-panel {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  padding: 10px 12px;
  border: 1px solid var(--border-soft);
  border-radius: var(--radius-md);
  background: var(--surface);
}

.emoji-root-field {
  display: flex;
  align-items: center;
  gap: 6px;
  flex: 1;
  min-width: 240px;
  color: var(--muted);
  font-size: var(--fs-body-sm);
}

.emoji-root-field .n-input {
  flex: 1;
  min-width: 0;
}

.emoji-library-tools .n-select {
  width: 160px;
}

.library-emoji-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(96px, 1fr));
  gap: 8px;
}

.library-emoji-card {
  position: relative;
  display: flex;
  flex-direction: column;
  gap: 3px;
  padding: 6px;
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  background: var(--surface);
  color: var(--text);
  font-size: var(--fs-body-sm);
  min-width: 0;
  content-visibility: auto;
  contain-intrinsic-size: auto 128px;
  cursor: pointer;
  transition: border-color var(--dur-fast) var(--ease), background-color var(--dur-fast) var(--ease);
}

.library-emoji-card:hover,
.library-emoji-card:focus-visible {
  border-color: var(--accent);
}

/* 预览栏里正显示的那一张 */
.library-emoji-card.current {
  border-color: var(--accent);
  background: var(--accent-soft);
}

.library-emoji-card.current:focus-visible {
  outline: 1px solid var(--accent-bright);
  outline-offset: 1px;
}

.emoji-star:disabled {
  opacity: 0.5;
  cursor: default;
}

/* 预览栏的上一张 / 下一张：夹着文件名一行。 */
.preview-nav {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 8px;
}

.preview-nav .preview-title {
  flex: 1;
  min-width: 0;
  margin: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.nav-btn {
  flex-shrink: 0;
  width: 28px;
  height: 28px;
  padding: 0;
}

.nav-btn :deep(.app-icon) {
  width: 14px;
  height: 14px;
}

/* 分页条的样式在 components/AssetPagination.vue 里（四处共用）。 */
.emoji-page-summary {
  margin: 6px 0 0;
  text-align: center;
  color: var(--muted);
  font-size: var(--fs-caption);
}

.library-emoji-card.favorite {
  border-color: var(--accent);
}

.library-emoji-card img {
  width: 100%;
  height: 80px;
  object-fit: contain;
  border-radius: var(--radius-sm);
  background: var(--mat-dark);
}

.library-emoji-card span,
.library-emoji-card small {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.library-emoji-card small {
  color: var(--muted);
  font-size: var(--fs-caption);
}

.emoji-star {
  position: absolute;
  top: 6px;
  right: 6px;
  width: 24px;
  height: 24px;
  padding: 0;
  border-radius: 4px;
  background: rgba(0, 0, 0, 0.55);
  color: var(--accent-bright);
}

.emoji-star :deep(.app-icon) {
  width: 15px;
  height: 15px;
}

/* 发现面板：按（作品，角色）分组，组头能改作品/角色名再链接。 */
.discover-panel {
  gap: 6px;
}

.discover-group {
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  padding: 8px;
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.discover-group-head {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}

.discover-field {
  min-width: 110px;
  flex: 1;
}

.discover-file {
  display: flex;
  align-items: center;
  gap: 8px;
  cursor: pointer;
  font-size: var(--fs-body-sm);
  min-width: 0;
}

.discover-file-name {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.sec {
  font-weight: 600;
  margin-bottom: 8px;
}

/* 管理（R34）：子视图条、操作栏、导入面板、素材包列表、标签 chips，都复用全局
   .btn / .hint / .error / .asset-grid / .asset-item，只补布局和小的局部样式。 */
.manage-toggle {
  flex-shrink: 0;
}

.manage-banner {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  padding-bottom: 8px;
  border-bottom: 1px solid var(--border-soft);
}

.manage-banner-hint {
  color: var(--muted);
  font-size: var(--fs-caption);
}

.manage-bar {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  flex-shrink: 0;
}

.manage-split {
  justify-content: space-between;
  padding-bottom: 10px;
  border-bottom: 1px solid var(--border-soft);
}

.manage-group {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.batch-info {
  color: var(--muted);
  font-size: var(--fs-body-sm);
}

.manage-panel {
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  background: var(--surface);
  padding: 10px 12px;
  display: flex;
  flex-direction: column;
  gap: 8px;
  flex-shrink: 0;
}

.manage-paths {
  word-break: break-all;
  margin: 0;
}

.import-form {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}

.manage-input {
  min-width: 140px;
}

.pack-path-input {
  flex: 1;
  min-width: 260px;
}

.check-label {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  color: var(--muted);
  font-size: var(--fs-body-sm);
  cursor: pointer;
  white-space: nowrap;
}

.import-results {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.import-results .hint {
  margin: 0;
}

.import-result {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.pack-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.pack-row {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 8px 10px;
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  background: var(--surface);
  cursor: pointer;
  min-width: 0;
}

.pack-row:hover {
  border-color: var(--accent);
}

.pack-row.current {
  border-color: var(--accent);
  background: var(--accent-soft);
}

.pack-name {
  font-weight: 600;
  white-space: nowrap;
}

.pack-path {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  color: var(--muted);
  font-size: var(--fs-body-sm);
}

.pack-source {
  color: var(--muted);
  font-size: var(--fs-body-sm);
  white-space: nowrap;
}

/* 管理卡片：复选框固定在卡片左上，不挤占缩略图。 */
.manage-card {
  position: relative;
  cursor: pointer;
}

.manage-check {
  position: absolute;
  top: 8px;
  left: 8px;
  z-index: 1;
}

.manage-star {
  align-self: flex-start;
}

.tag-row {
  display: flex;
  gap: 4px;
  flex-wrap: wrap;
  white-space: normal;
}


.tag-editor {
  display: flex;
  gap: 6px;
  align-items: center;
  margin-bottom: 8px;
}

.tag-editor .manage-input {
  flex: 1;
  min-width: 0;
}

/* 空态别只剩一行字贴在顶上：居中放、留够上下空白（L-16）。 */
.empty-note {
  text-align: center;
  padding: 48px 16px;
}
</style>
