import {renderRunLedger} from './run-ledger-view.mjs'
import {statusBadge} from '../components/status-badge.mjs'
import {mountChangeImpactPanel} from './change-impact-panel.mjs'
import {renderCombinationRows} from './combination-result-table.mjs'

// Keep termination, structural coverage and semantic review visible separately.
export function renderOutputDiagnostics(host,report,raw=''){
  const doc=host.ownerDocument
  const make=(tag,text)=>{const el=doc.createElement(tag);if(text!==undefined)el.textContent=text;return el}
  host.replaceChildren()
  const counts=report.counts||{}, diagnostics=report.diagnostics||[]
  host.append(make('p','終了情報 '+(report.termination||'UNKNOWN')+' · 期待義務 '+(report.expectedCount??'未確定')+
    ' · 返却record '+(report.returnedRecordCount??'未確定')+' · 有効候補 '+(report.acceptedCount??'未確定')),
    make('p','残存義務 '+(report.remaining?.length??'未確定')+' · 意味レビュー '+(report.review?.length??'未確定')+
      ' · 診断 '+(counts.diagnostics??diagnostics.length)+' · 構造完了 '+(report.structuralComplete?'確認済み':'未確認')))
  if(!diagnostics.length){host.append(make('p','診断なし。意味的な網羅性は別途確認してください。'));return}
  const nav=make('nav'),prev=make('button','前へ'),next=make('button','次へ'),page=make('span')
  prev.type=next.type='button';nav.append(prev,page,next)
  const list=make('div'),detail=make('pre')
  list.style.cssText='max-height:18rem;overflow:auto;display:grid;gap:.25rem'
  detail.style.cssText='white-space:pre-wrap;overflow-wrap:anywhere;max-height:16rem;overflow:auto'
  detail.setAttribute('aria-label','診断根拠とAI出力')
  host.append(nav,list,detail)
  let index=0
  function draw(){
    list.replaceChildren();detail.textContent='診断を選択して根拠を確認してください。'
    const pages=Math.ceil(diagnostics.length/50)
    page.textContent=(index+1)+' / '+pages;prev.disabled=index===0;next.disabled=index+1>=pages
    for(const d of diagnostics.slice(index*50,(index+1)*50)){
      const b=make('button',[d.kind,d.certainty,d.obligationKey?.join(' / '),d.evidence?.reason].filter(Boolean).join(' · '))
      b.type='button';b.onclick=()=>{
        const line=d.evidence?.line
        const source=Number.isInteger(line)&&line>0?String(raw).split('\n')[line-1]:null
        detail.textContent=JSON.stringify({diagnostic:d,outputLine:source?.slice(0,20000)},null,2)
      };list.append(b)
    }
  }
  prev.onclick=()=>{index--;draw()};next.onclick=()=>{index++;draw()};draw()
}

export function setupPlannerWorkbench(button,{request,snapshot}){
  const dialog=document.createElement('dialog')
  dialog.className='decision-preview'
  dialog.setAttribute('aria-label','AIタスク計画')
  dialog.innerHTML='<header><strong>AIタスク計画</strong><button data-close>閉じる</button></header>'+
    '<p>計画は実行や要求の承認を意味しません。</p>'+
    '<label>状態 <select data-status-filter><option value="">すべて</option><option>PLANNED</option>'+
    '<option>BLOCKED</option><option>SUPERSEDED</option></select></label><p role="status" data-status></p>'+
    '<div style="display:grid;grid-template-columns:1fr 2fr;gap:1rem"><section>'+
    '<p data-page-states></p>'+
    '<div class="decision-scroll"><table><thead><tr><th>タスク</th><th>状態</th></tr></thead><tbody></tbody></table></div>'+
    '<nav><button data-prev>前へ</button><span data-page></span><button data-next>次へ</button></nav></section>'+
    '<section><h3>主原文と期待義務</h3><div data-primary></div><h3>補助文脈</h3><div data-context></div>'+
    '<h3>選択した原文</h3><pre data-source-preview></pre>'+
    '<h3>予算・依存</h3><pre data-budget></pre></section></div>'+
    '<details><summary>分割・統合</summary><p>同じ shard のタスクを選択して差分を確認します。</p>'+
    '<select data-operation><option value="split">分割</option><option value="merge">統合</option></select> '+
    '<select data-reason-code><option>BUDGET_EXCEEDED</option><option>OUTPUT_TRUNCATED</option></select> '+
    '<label>担当 <input data-actor></label> <label>理由 <input data-reason></label> '+
    '<button data-preview>差分を確認</button> <button data-save disabled>保存</button><pre data-diff></pre></details>'+
    '<details><summary>予算・品質上限の再計画プレビュー</summary>'+
    '<p>選択タスクの shard を新しい設定で試算します。品質評価は未実行です。</p>'+
    '<textarea data-budget-options rows="10" style="width:100%"></textarea>'+
    '<button data-budget-preview>割当差分を試算</button><div data-budget-summary role="status"></div>'+
    '<details><summary>予算 manifest 詳細</summary><pre data-budget-diff></pre></details></details>'
  dialog.insertAdjacentHTML('beforeend','<details open><summary>永続実行台帳・再開</summary>'+
    '<p>選択タスクの状態を取得してから操作します。手動引継ぎは外部送信を行いません。</p>'+
    '<button data-run-load>状態を取得</button> <button data-run-package>引継ぎ JSON</button>'+
    '<details data-queue-panel><summary>実行キュー（shard）</summary>'+
    '<label>状態 <select data-queue-state><option value="">すべて</option></select></label> '+
    '<button data-queue-refresh>更新</button> <button data-queue-locate>選択タスクを表示</button> <label><input type="checkbox" data-queue-follow>5秒ごとに更新</label>'+
    '<p data-queue-count role="status"></p><div class="decision-scroll"><table><thead><tr>'+
    '<th>タスク</th><th>状態</th><th>優先度</th><th>Attempt 数</th><th>理由・依存</th></tr></thead>'+
    '<tbody data-queue-rows></tbody></table></div><nav><button data-queue-prev>前へ</button> '+
    '<span data-queue-page></span> <button data-queue-next>次へ</button></nav>'+
    '<nav><button data-task-prev disabled>前のタスク</button> <span data-task-position></span> '+
    '<button data-task-next disabled>次のタスク</button></nav></details>'+
    '<div data-run-summary role="status"></div>'+
    '<label>担当 <input data-run-actor></label> '+
    '<label>理由 <input data-run-reason></label> '+
    '<select data-run-op><option value="initialize">台帳作成</option><option value="claim">取得・開始</option>'+
    '<option value="pause">停止要求</option><option value="resume">再開待ちに戻す</option>'+
    '<option value="cancel">取消要求</option><option value="confirm-cancel">外部停止を確認して取消確定</option>'+
    '<option value="recover">期限切れ lease 復旧</option>'+
    '<option value="preview-output">JSONL 完全性プレビュー</option>'+
    '<option value="preview-contract">構造化 JSONL プレビュー</option><option value="submit-contract">構造化 JSONL 検査・登録</option>'+
    '<option value="exchange-profiles">AI 接続能力一覧</option><option value="exchange-export">手動交換ファイル出力</option>'+
    '<option value="exchange-preview">交換結果プレビュー</option><option value="exchange-submit">交換結果を検査・登録</option>'+
    '<option value="resolve-output">意味的診断のレビュー</option></select> '+
    '<p data-run-impact></p><details data-cancel-impact hidden><summary>取消の依存影響</summary>'+
    '<button data-cancel-preview>影響を取得</button> <button data-cancel-prev disabled>前へ</button> '+
    '<button data-cancel-next disabled>次へ</button><p data-cancel-count role="status"></p><pre data-cancel-rows></pre></details>'+
    '<button data-run-apply disabled>操作を実行</button><p data-run-feedback role="status"></p>'+
    '<div><label>待機優先度（小さい値が先） <input data-priority type="number" min="-1000" max="1000" value="0"></label> '+
    '<button data-priority-preview disabled>順序を試算</button> <button data-priority-apply disabled>優先度を保存</button>'+
    '<pre data-priority-result role="status"></pre></div>'+
    '<div><span data-plan-state></span> <button data-plan-control disabled>計画の新規取得を停止</button></div>'+
    '<label>結果 JSON <textarea data-run-payload rows="6" style="width:100%"></textarea></label>'+
    '<div data-run-diagnostics></div><div data-run-ledger></div><details data-run-details><summary>台帳・checkpoint 詳細</summary>'+
    '<label>義務一覧 <select data-run-section><option value="remaining">残存</option><option value="committed">確定</option>'+
    '<option value="staged">受信済み</option><option value="attempts">Attempt</option><option value="subscription">外部AI実行履歴</option>'+
    '<option value="dependencies">依存</option><option value="conflicts">競合</option><option value="events">実行イベント</option></select></label> '+
    '<label><input type="checkbox" data-event-follow>最新イベントを追従</label> <button data-run-prev disabled>前へ</button> '+
    '<button data-run-next disabled>次へ</button><span data-run-detail-count></span><pre data-run-detail></pre>'+
    '<pre data-run-state></pre></details></details>')
  dialog.insertAdjacentHTML('beforeend','<details><summary>原文・要求の根拠台帳</summary>'+
    '<p>実行台帳の確定候補から shard の双方向対応を確認します。引用一致と意味レビューは別に管理します。</p>'+
    '<label>リンク ID <input data-ev-link></label> <label>意味判定 <select data-ev-status>'+
    '<option>SUPPORTED</option><option>PARTIALLY_SUPPORTED</option><option>CONTRADICTED</option><option>UNCERTAIN</option>'+
    '</select></label><button data-ev-preview>台帳差分を確認</button> '+
    '<button data-ev-review>レビュー差分を確認</button> <button data-ev-save disabled>差分を保存</button>'+
    '<div style="max-height:18rem;overflow:auto"><table><thead><tr><th>要求・field</th><th>根拠・位置</th><th>意味判定</th></tr></thead>'+
    '<tbody data-ev-links></tbody></table></div><pre data-ev-quote></pre>'+
    '<details><summary>原文側の対応</summary><div data-ev-source></div></details>'+
    '<details><summary>手動 field リンク</summary><textarea data-ev-manual rows="5" style="width:100%"></textarea>'+
    '<button data-ev-add>リンク差分を確認</button></details>'+
    '<div data-ev-comparison></div><pre data-ev-result></pre></details>')
  dialog.insertAdjacentHTML('beforeend','<details><summary>要求なし・対象外の独立レビュー</summary>'+
    '<p>実行台帳で状態を取得し、担当と理由を入力してください。独立確認用の出力には初回判定を含めません。</p>'+
    '<label>否定義務 ID <input data-neg-id></label> <button data-neg-list>一覧・集計</button> '+
    '<button data-neg-packet>独立確認用原文</button><div data-neg-packet-view></div><p>操作 JSON</p>'+
    '<div style="max-height:14rem;overflow:auto"><table><thead><tr><th>原文</th><th>観点</th><th>状態</th></tr></thead>'+
    '<tbody data-neg-rows></tbody></table></div>'+
    '<textarea data-neg-command rows="9" style="width:100%"></textarea> '+
    '<button data-neg-preview>差分を確認</button> <button data-neg-save disabled>差分を保存</button>'+
    '<pre data-neg-result></pre></details>')
  dialog.insertAdjacentHTML('beforeend','<details><summary>分析 Pass と独立入力</summary>'+
    '<p>実行台帳の状態を取得してから操作します。手動環境のセッション隔離は未検証です。</p>'+
    '<label>非秘密のセッション識別子 <input data-pass-session></label> '+
    '<button data-pass-overview>Pass 状態</button> <button data-pass-package>独立入力を取得</button> '+
    '<button data-pass-prepare disabled>入力 digest を記録</button>'+
    '<details><summary>先行回答混入を記録</summary><label>Attempt <input data-pass-attempt></label> '+
    '<label>根拠 <input data-pass-evidence></label><button data-pass-contaminate>隔離を記録</button></details>'+
    '<p><button data-pass-prev>前の義務</button> <button data-pass-matrix>Pass matrix</button> '+
    '<button data-pass-next>次の義務</button></p><div style="max-height:18rem;overflow:auto"><table><tbody data-pass-rows></tbody></table></div>'+
    '<div data-pass-summary role="status"></div><details><summary>Pass 詳細・入力 package</summary>'+
    '<pre data-pass-result></pre></details></details>')
  dialog.insertAdjacentHTML('beforeend','<details><summary>Pass 間の意味的差分</summary>'+
    '<p>両 Pass で受理された共通義務を比較します。形式モデルが未指定の場合、意味的等価は確定しません。</p>'+
    '<label>左 Pass <input data-cmp-a></label> <label>右 Pass <input data-cmp-b></label> '+
    '<label>探索上限 <input data-cmp-limit type="number" min="1" max="10000" value="10000"></label>'+
    '<label>確認済み二値モデル JSON（任意）<textarea data-cmp-model rows="3">null</textarea></label>'+
    '<button data-cmp-preview>比較プレビュー</button> <button data-cmp-save disabled>比較を保存</button>'+
    '<p><label>比較 ID <input data-cmp-id></label> <button data-cmp-prev>前へ</button> '+
    '<button data-cmp-page>保存済み比較</button> <button data-cmp-next>次へ</button></p>'+
    '<div style="max-height:18rem;overflow:auto"><table><thead><tr><th>義務</th><th>差分</th><th>対応</th></tr></thead>'+
    '<tbody data-cmp-rows></tbody></table></div>'+
    '<section><h4>対象義務の原文</h4><p data-cmp-source-meta></p>'+
    '<nav><button data-cmp-source-prev disabled>原文の前へ</button> <button data-cmp-source-next disabled>原文の次へ</button></nav>'+
    '<pre data-cmp-source style="max-height:20rem;overflow:auto;white-space:pre-wrap"></pre>'+
    '<small>引用一致と意味の支持は別に確認してください。</small></section>'+
    '<div style="display:grid;grid-template-columns:1fr 1fr;gap:1rem"><section><h4>左 Pass</h4><pre data-cmp-left></pre></section>'+
    '<section><h4>右 Pass</h4><pre data-cmp-right></pre></section></div>'+
    '<table><thead><tr><th>項目</th><th>左</th><th>右</th></tr></thead><tbody data-cmp-fields></tbody></table>'+
    '<p data-cmp-counterexample></p><pre data-cmp-formal></pre>'+
    '<label>差分 ID <input data-cmp-group></label> <select data-cmp-decision><option>ACCEPT_DIFFERENCE</option>'+
    '<option>DISMISS</option><option>NEEDS_CONTEXT</option></select> '+
    '<button data-cmp-review-preview>レビュー確認</button> <button data-cmp-review-save disabled>レビュー保存</button>'+
    '<pre data-cmp-result></pre></details>')
  dialog.insertAdjacentHTML('beforeend','<details><summary>抽出漏れレビュー</summary>'+
    '<p>実行台帳の状態を取得し、担当と理由を入力してください。盲検入力の外部環境は未検証です。</p>'+
    '<select data-gap-op><option value="gap-create">レビュー計画作成</option><option value="gap-page">義務一覧</option>'+
    '<option value="gap-input">レビュー入力生成</option><option value="gap-submit">レビュー結果登録</option>'+
    '<option value="gap-transition">指摘状態変更</option><option value="gap-recheck">再レビュー義務作成</option>'+
    '<option value="gap-negative-compare">否定レビュー比較作成</option></select> <button data-gap-run>実行</button>'+
    '<textarea data-gap-payload rows="8" style="width:100%"></textarea>'+
    '<nav><button data-gap-prev>前へ</button> <span data-gap-count></span> <button data-gap-next>次へ</button></nav>'+
    '<div style="max-height:15rem;overflow:auto"><table><thead><tr><th>原文</th><th>観点</th><th>方式</th><th>状態</th></tr></thead>'+
    '<tbody data-gap-rows></tbody></table></div>'+
    '<div style="display:grid;grid-template-columns:1fr 1fr;gap:1rem"><section><h4>原文・関連文脈</h4><pre data-gap-source></pre></section>'+
    '<section><h4>対応する要求・レビュー入力</h4><pre data-gap-compare></pre></section></div>'+
    '<h4>指摘</h4><div data-gap-findings></div><pre data-gap-result></pre></details>')
  dialog.insertAdjacentHTML('beforeend','<details><summary>章間参照の棚卸し</summary>'+
    '<p>現在の仕様範囲に含まれる文書から参照候補を抽出します。意味確認は未完了です。</p>'+
    '<button data-ref-preview>候補を確認</button> <button data-ref-save disabled>棚卸しを保存</button>'+
    '<p data-ref-coverage></p><nav><button data-ref-prev>前へ</button> <span data-ref-count></span> <button data-ref-next>次へ</button></nav>'+
    '<div style="max-height:16rem;overflow:auto"><table><thead><tr><th>参照元</th><th>参照</th><th>解決</th><th>レビュー</th></tr></thead><tbody data-ref-rows></tbody></table></div>'+
    '<div style="display:grid;grid-template-columns:1fr 1fr;gap:1rem"><section><h4>参照元</h4><pre data-ref-source></pre></section>'+
    '<section><h4>参照先候補</h4><pre data-ref-target></pre></section></div>'+
    '<details><summary>参照のレビューと追跡</summary><select data-ref-op><option>reference-review-preview</option>'+
    '<option>reference-review</option><option>reference-trace</option><option>reference-detail</option></select> <button data-ref-run>実行</button>'+
    '<textarea data-ref-payload rows="6" style="width:100%"></textarea></details>'+
    '<pre data-ref-result></pre></details>')
  dialog.insertAdjacentHTML('beforeend','<details><summary>意味グラフ・資源探索</summary>'+
    '<p>原文根拠付きのグラフ候補を登録し、選択資源の関連を確認します。</p>'+
    '<input data-graph-run-id placeholder="原子化実行 ID"> <button data-graph-atoms>要求候補から取込</button> '+
    '<textarea data-graph-spec rows="6" style="width:100%" placeholder="nodes / edges / evidence"></textarea>'+
    '<button data-graph-preview>登録プレビュー</button> <button data-graph-save disabled>登録</button> '+
    '<button data-graph-page>関連一覧</button> <button data-graph-prev>前へ</button> <button data-graph-next>次へ</button> '+
    '<button data-graph-history>版履歴</button> <input data-graph-version type="number" min="1" placeholder="版"> '+
    '<button data-graph-bindings>過去の仕様範囲</button> <input data-graph-binding placeholder="旧 binding"> '+
    '<button data-rebase-preview>再照合プレビュー</button> <button data-rebase-save disabled>再照合保存</button> '+
    '<span data-graph-count></span> <label>指摘上限 <input data-explore-max-findings type="number" min="1" max="1000" value="100" style="width:6rem"></label> '+
    '<label>処理上限 <input data-explore-max-steps type="number" min="1" max="1000000" value="100000" style="width:8rem"></label> '+
    '<button data-graph-explore>探索</button> <button data-graph-resume disabled>探索を再開</button> <span data-explore-status></span> '+
    '<select data-explore-kind><option>findings</option><option>obligations</option><option>frontier</option><option>unparsedSources</option></select> '+
    '<button data-explore-prev>探索結果 前へ</button> <button data-explore-next>探索結果 次へ</button> '+
    '<input data-scan-id placeholder="原文 occurrence ID"> <select data-scan-state><option>REVIEWED</option><option>NO_RELATION</option><option>PARTIAL</option></select> '+
    '<button data-scan-preview>原文確認</button> <button data-scan-save disabled>確認結果を保存</button> '+
    '<input data-graph-node placeholder="資源・ノード ID">'+
    '<div style="max-height:16rem;overflow:auto"><table><thead><tr><th>辺</th><th>起点</th><th>関係</th><th>対象</th><th>状態</th></tr></thead>'+
    '<tbody data-graph-rows></tbody></table></div><select data-graph-decision><option>CONFIRMED</option><option>REJECTED</option><option>AMBIGUOUS</option></select> '+
    '<button data-graph-review-preview>審査プレビュー</button> <button data-graph-review disabled>審査確定</button><pre data-graph-result></pre></details>')
  dialog.insertAdjacentHTML('beforeend','<details><summary>条件組合せ探索</summary>'+
    '<p>原文根拠付きの条件・要求を登録し、別担当者の承認後に分割生成します。</p>'+
    '<textarea data-comb-spec rows="7" style="width:100%" placeholder="domains / requirements / targets / evidence"></textarea>'+
    '<button data-comb-groups>意味グラフの共有資源候補</button> '+
    '<button data-comb-preview>仕様プレビュー</button> <button data-comb-save disabled>仕様保存</button> '+
    '<input data-comb-digest placeholder="仕様 digest" style="width:24rem"> '+
    '<select data-comb-section><option>requirements</option><option>domains</option><option>constraints</option><option>evidence</option></select> '+
    '<input data-comb-spec-offset type="number" min="0" value="0" style="width:5rem"> <button data-comb-spec-page>仕様根拠を表示</button> '+
    '<button data-comb-approve-preview>承認プレビュー</button> <button data-comb-approve disabled>承認</button> '+
    '<button data-comb-generate>次の組合せを生成</button> <input data-comb-offset value="0" inputmode="numeric" aria-label="開始番号"> '+
    '<select data-comb-state><option value="">全状態</option><option>DEFINED</option><option>PARTIALLY_DEFINED</option>'+
    '<option>UNDEFINED_CANDIDATE</option><option>OVERLAP_CANDIDATE</option><option>CONFLICT_CANDIDATE</option><option>UNKNOWN</option><option>NOT_APPLICABLE</option></select> '+
    '<button data-comb-page>行を表示</button> <button data-comb-prev>前へ</button> <button data-comb-next>次へ</button> '+
    '<button data-comb-target-prev>出力列 前へ</button> <button data-comb-target-next>出力列 次へ</button> '+
    '<button data-comb-frontier>未探索範囲</button> <button data-comb-resume disabled>指定番号の未探索範囲を再開</button><p data-comb-count role="status"></p>'+
    '<div style="display:grid;grid-template-columns:minmax(0,3fr) minmax(12rem,1fr);gap:.5rem">'+
    '<div style="overflow:auto;max-height:24rem"><table><thead data-comb-head></thead><tbody data-comb-rows></tbody></table></div>'+
    '<section><strong>選択行・原文根拠</strong><div data-comb-evidence></div></section></div><pre data-comb-result></pre></details>')
  dialog.insertAdjacentHTML('beforeend','<details><summary>動作シーケンス探索</summary>'+
    '<p>表示する波形は生成した刺激候補です。実測波形と到達性は未確認です。</p>'+
    '<textarea data-seq-spec rows="7" style="width:100%" placeholder="events / observations / rules / policy / evidence"></textarea>'+
    '<button data-seq-preview>仕様プレビュー</button> <button data-seq-save disabled>保存</button> '+
    '<input data-seq-digest placeholder="仕様 digest" style="width:24rem"> '+
    '<button data-seq-approve-preview>承認プレビュー</button> <button data-seq-approve disabled>承認</button> '+
    '<button data-seq-generate>次のチャンクを生成</button> <input data-seq-offset value="0" inputmode="numeric" style="width:6rem"> '+
    '<button data-seq-page>一覧</button> <button data-seq-prev>前へ</button> <button data-seq-next>次へ</button> '+
    '<p data-seq-count role="status"></p><div style="display:grid;grid-template-columns:minmax(10rem,1fr) minmax(0,3fr);gap:.5rem">'+
    '<div style="max-height:22rem;overflow:auto"><table><thead><tr><th>番号</th><th>観測</th></tr></thead><tbody data-seq-rows></tbody></table></div>'+
    '<section style="min-width:0"><div data-seq-wave style="overflow:auto"></div><div data-seq-observations></div></section></div>'+
    '<pre data-seq-result></pre></details>')
  dialog.insertAdjacentHTML('beforeend','<details><summary>形式検査・反例</summary>'+
    '<p>型付きモデルの原文対応を独立レビューしてから実行します。有限結果は指定境界内に限ります。</p>'+
    '<textarea data-fm-spec rows="8" style="width:100%" placeholder="types / evidence / assumptions / obligations / approximation"></textarea>'+
    '<button data-fm-evidence>原文根拠 ID を解決</button> <button data-fm-preview>モデル確認</button> <button data-fm-save disabled>保存</button> '+
    '<input data-fm-digest placeholder="モデル digest" style="width:22rem"> '+
    '<button data-fm-review>独立承認確認</button> <button data-fm-approve disabled>承認</button> '+
    '<button data-fm-run>次の検査を実行</button> <button data-fm-page>一覧</button> '+
    '<input data-fm-offset type="number" min="0" value="0" style="width:5rem"> '+
    '<p data-fm-status role="status"></p><div style="max-height:18rem;overflow:auto"><table><thead><tr><th>義務</th><th>結果</th><th>解釈</th></tr></thead><tbody data-fm-rows></tbody></table></div>'+
    '<div style="display:grid;grid-template-columns:1fr 1fr;gap:.5rem"><section><h4>原文根拠・形式モデル</h4><pre data-fm-source></pre></section>'+
    '<section><h4>Solver 証跡・反例</h4><button data-fm-retry disabled>未決着を再実行</button> '+
    '<button data-fm-diagnose disabled>仮定感度を検査</button><div data-fm-trace style="overflow:auto"></div><pre data-fm-result></pre></section></div></details>')
  dialog.insertAdjacentHTML('beforeend','<details><summary>仕様指摘・反証レビュー</summary>'+
    '<p>検出結果を参照して候補を登録します。原因確定、修正検証、閉鎖には独立レビューが必要です。</p>'+
    '<button data-fnd-page>指摘一覧</button> <button data-fnd-prior>旧版一覧</button> <button data-fnd-stats>集計</button> '+
    '<input data-fnd-offset type="number" min="0" value="0" style="width:5rem"> '+
    '<input data-fnd-id placeholder="Finding ID"> <button data-fnd-detail>詳細・履歴</button> <button data-fnd-similar>重複候補</button>'+
    '<div style="max-height:18rem;overflow:auto"><table><thead><tr><th>ID</th><th>状態</th><th>対象</th><th>原因</th></tr></thead><tbody data-fnd-rows></tbody></table></div>'+
    '<div style="display:grid;grid-template-columns:1fr 1fr;gap:.5rem"><section><h4>検出根拠・反証・修正履歴</h4>'+
    '<button data-fnd-history-next disabled>次の履歴</button><pre data-fnd-detail-view></pre></section>'+
    '<section><h4>操作プレビュー</h4><p>action、findingId、expectedRevisions を指定してください。新規は revision 0 です。</p>'+
    '<textarea data-fnd-command rows="12" style="width:100%" placeholder="JSON command"></textarea> '+
    '<button data-fnd-source>検出元を確認</button> <button data-fnd-preview>変更確認</button> <button data-fnd-apply disabled>適用</button>'+
    '<pre data-fnd-result></pre></section></div></details>')
  dialog.insertAdjacentHTML('beforeend','<details><summary>多軸カバレッジ</summary>'+
    '<p>期待集合と処理・定義・承認・到達・PASS を個別に集計します。</p>'+
    '<button data-cov-catalog>分類取得</button> <select data-cov-family></select> <select data-cov-axis></select> '+
    '<label>上流集合の指定 <textarea data-cov-selection rows="3" style="width:100%">{}</textarea></label>'+
    '<button data-cov-start>集計開始</button> <button data-cov-step>次のチャンク</button> '+
    '<button data-cov-cancel>中断</button> <button data-cov-resume>再開</button> <button data-cov-refresh>差分更新</button> '+
    '<input data-cov-id placeholder="Snapshot ID" style="width:23rem"> '+
    '<select data-cov-view><option>remaining</option><option>numerator</option><option>denominator</option><option>excluded</option><option>unapproved</option></select> '+
    '<input data-cov-offset type="number" min="0" value="0" style="width:5rem"> '+
    '<button data-cov-page>義務一覧</button> <button data-cov-groups>階層集計</button> '+
    '<button data-cov-verify>全件照合</button> <input data-cov-other placeholder="比較 Snapshot ID" style="width:16rem"> '+
    '<button data-cov-history>履歴</button> <input data-cov-binding placeholder="旧 binding" style="width:16rem"> '+
    '<button data-cov-compare>版比較</button>'+
    '<p data-cov-status role="status"></p><div style="max-height:22rem;overflow:auto"><table><thead><tr><th>ID</th><th>処理</th><th>定義</th><th>承認</th><th>参照</th></tr></thead><tbody data-cov-rows></tbody></table></div>'+
    '<pre data-cov-result></pre></details>')
  dialog.insertAdjacentHTML('beforeend','<details><summary>SEC-026 完了判定</summary>'+
    '<p>段階別の必須ゲートを原本と証跡から再計算します。承認には実行台帳の担当と理由を使用します。</p>'+
    '<button data-cg-catalog>ゲート一覧</button> <label>ポリシー JSON <textarea data-cg-policy rows="5" style="width:100%">{"stage":"L0_IMPORT","revision":"1","metrics":{}}</textarea></label>'+
    '<button data-cg-preview>ポリシー試算</button> <button data-cg-save disabled>保存</button> '+
    '<input data-cg-pid placeholder="Policy ID" style="width:20rem"> '+
    '<button data-cg-rpreview>独立承認を確認</button> <button data-cg-review disabled>承認</button> '+
    '<button data-cg-evaluate>完了判定</button> <button data-cg-history>履歴</button> '+
    '<input data-cg-eid placeholder="Evaluation ID" style="width:20rem"> <button data-cg-current>現行確認</button> '+
    '<button data-cg-apreview>最終承認を確認</button> <button data-cg-approve disabled>最終承認</button>'+
    '<p data-cg-status role="status"></p><div style="max-height:20rem;overflow:auto"><table><thead><tr><th>ゲート</th><th>状態</th><th>理由</th></tr></thead><tbody data-cg-rows></tbody></table></div>'+
    '<pre data-cg-detail></pre><label>例外 JSON <textarea data-cg-ex rows="5" style="width:100%">{}</textarea></label>'+
    '<button data-cg-xpreview>例外試算</button> <button data-cg-xsave disabled>例外保存</button> '+
    '<input data-cg-xid placeholder="Exception ID" style="width:20rem"> '+
    '<button data-cg-xreviewpreview>独立審査を確認</button> <button data-cg-xreview disabled>例外承認</button></details>')
  dialog.insertAdjacentHTML('beforeend','<details><summary>SEC-027 Retry Workbench</summary>'+
    '<p>完了判定の残件を指定し、選択タスクの原文に対応する範囲だけを再投入します。</p>'+
    '<button data-rt-catalog>原因・戦略</button> <button data-rt-page>履歴</button> <button data-rt-ready>待機キュー</button> '+
    '<label>操作 JSON <textarea data-rt-json rows="7" style="width:100%">{"revision":"1"}</textarea></label>'+
    '<select data-rt-op><option value="policy">ポリシー</option><option value="review">ポリシー独立承認</option>'+
    '<option value="plan">再投入計画</option></select> <button data-rt-preview>試算</button> <button data-rt-save disabled>保存</button> '+
    '<label>変更影響 Plan ID <input data-rt-change-id style="width:22rem"></label> '+
    '<button data-rt-bind>現行Passとの対応を試算</button> <button data-rt-bind-next disabled>対応の次ページ</button> '+
    '<label>Job ID <input data-rt-id style="width:22rem"></label> <label>Policy ID <input data-rt-pid style="width:20rem"></label> '+
    '<select data-rt-action><option value="detail">詳細</option><option value="handoff">手動引継ぎ</option>'+
    '<option value="release">待機解除</option><option value="claim">取得</option><option value="submit">結果検査・保存</option>'+
    '<option value="failure">失敗記録</option><option value="pause">中断</option><option value="cancel">取消</option>'+
    '<option value="recover">復旧</option><option value="dispatch">優先キューから取得</option></select> <button data-rt-exec>操作</button>'+
    '<button data-rt-inspect>再開範囲を確認</button> <button data-rt-next disabled>残件の次ページ</button> '+
    '<p data-rt-recovery role="status"></p><p data-rt-status role="status"></p><pre data-rt-result></pre></details>')
  dialog.insertAdjacentHTML('beforeend','<details><summary>SEC-028 変更影響</summary>'+
    '<p>旧世代と現行世代の差分、依存探索、再評価対象を確認します。</p>'+
    '<label>Plan ID <input data-ch-id style="width:24rem"></label> '+
    '<label>操作 JSON <textarea data-ch-json rows="6" style="width:100%">{"oldGeneration":1}</textarea></label>'+
    '<select data-ch-op><option value="catalog">分類一覧</option><option value="build">差分計画作成</option>'+
    '<option value="history">履歴</option><option value="summary">集計</option><option value="step">依存探索</option>'+
    '<option value="finalize">影響集計</option><option value="page">原文差分</option><option value="detail">原文比較</option><option value="impact-page">影響一覧</option>'+
    '<option value="requeue">再投入対象</option><option value="review-preview">独立審査試算</option>'+
    '<option value="review">独立審査保存</option><option value="apply-preview">適用試算</option><option value="apply">適用</option>'+
    '<option value="resolve">現行証跡照合</option><option value="resolution-preview">対応案試算</option>'+
    '<option value="resolution-save">対応案保存</option><option value="resolution-review-preview">対応審査試算</option>'+
    '<option value="resolution-review">対応審査保存</option></select> <button data-ch-run>実行</button>'+
    '<p data-ch-status role="status"></p><div data-ch-list style="max-height:14rem;overflow:auto"></div>'+
    '<div style="display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:.7rem">'+
    '<section><strong>旧版原文</strong><pre data-ch-before style="max-height:24rem;overflow:auto;white-space:pre-wrap"></pre></section>'+
    '<section><strong>新版原文</strong><pre data-ch-after style="max-height:24rem;overflow:auto;white-space:pre-wrap"></pre></section></div>'+
    '<pre data-ch-result></pre></details>')
  dialog.insertAdjacentHTML('beforeend','<details><summary>SEC-029 評価 Workbench</summary>'+
    '<p>正解、抽出 run、対応裁定をそれぞれ登録し、独立審査後に評価します。</p>'+
    '<select data-eval-kind><option value="dataset">正解データ</option><option value="run">抽出 run</option>'+
    '<option value="alignment">対応裁定</option></select> <label>入力 JSON <textarea data-eval-json rows="6" style="width:100%">{}</textarea></label>'+
    '<button data-eval-preview>試算</button> <button data-eval-save disabled>登録</button> '+
    '<label>ID <input data-eval-id style="width:24rem"></label> <button data-eval-rpreview>独立審査試算</button> '+
    '<button data-eval-review disabled>審査保存</button> '+
    '<select data-eval-action><option value="catalog">指標一覧</option><option value="history">履歴</option>'+
    '<option value="candidates">対応候補</option><option value="score">採点</option><option value="compare">比較</option>'+
    '<option value="detail">詳細ページ</option></select> <button data-eval-run>実行</button>'+
    '<p data-eval-status role="status"></p><div style="max-height:22rem;overflow:auto"><table>'+
    '<thead><tr><th>指標</th><th>値</th><th>分子 / 分母</th><th>状態</th></tr></thead><tbody data-eval-metrics></tbody></table></div>'+
    '<div data-eval-comparison></div><pre data-eval-result></pre></details>')
  dialog.insertAdjacentHTML('beforeend','<details><summary>SEC-030 Dataset Workbench</summary>'+
    '<p>合成候補、独立抽出、裁定を分離します。公開入力には正解を含めません。</p>'+
    '<label>Draft ID <input data-gd-id style="width:24rem"></label> '+
    '<select data-gd-op><option value="generate">合成候補生成</option><option value="import">ローカル候補取込</option>'+
    '<option value="history">履歴</option><option value="blind-package">独立抽出用一覧</option>'+
    '<option value="annotation-preview">抽出試算</option><option value="annotation">抽出保存</option>'+
    '<option value="review-preview">裁定試算</option><option value="review">裁定保存</option>'+
    '<option value="detail">原文・正解比較</option><option value="export">評価用出力</option><option value="scale-fixture">性能用原文生成</option>'+
    '<option value="fifo-oracle">FIFO oracle</option></select> '+
    '<label>操作 JSON <textarea data-gd-json rows="5" style="width:100%">{}</textarea></label>'+
    '<button data-gd-run>実行</button><p data-gd-status role="status"></p>'+
    '<div style="display:grid;grid-template-columns:1fr 1fr;gap:.5rem"><section><strong>原文</strong><pre data-gd-source></pre></section>'+
    '<section><strong>正解・裁定</strong><pre data-gd-gold></pre></section></div><pre data-gd-result></pre></details>')
  dialog.insertAdjacentHTML('beforeend','<details><summary>SEC-031 Mutation Workbench</summary>'+
    '<p>承認済み Golden 原文と型付き span から派生版を生成します。原本は変更しません。</p>'+
    '<label>Plan ID <input data-mu-plan style="width:24rem"></label> '+
    '<label>Mutation ID <input data-mu-id style="width:20rem"></label>'+
    '<label>操作 JSON <textarea data-mu-json rows="6" style="width:100%">{}</textarea></label>'+
    '<select data-mu-op><option value="catalog">演算子一覧</option><option value="history">履歴</option>'+
    '<option value="plan">計画試算・保存</option><option value="step">次の生成バッチ</option><option value="page">候補一覧</option>'+
    '<option value="detail">原文比較</option><option value="review-preview">審査試算</option><option value="review">審査保存</option>'+
    '<option value="blind-set">盲検パッケージ</option><option value="differential-package">差分パッケージ</option>'+
    '<option value="materialize">派生原文出力</option><option value="outcome-preview">検出裁定試算</option>'+
    '<option value="outcome">検出裁定保存</option><option value="score">採点</option></select> '+
    '<button data-mu-run>実行</button><p data-mu-status role="status"></p>'+
    '<div style="display:grid;grid-template-columns:1fr 1fr;gap:.5rem"><section><strong>原文</strong><pre data-mu-before></pre></section>'+
    '<section><strong>派生版</strong><pre data-mu-after></pre></section></div><pre data-mu-result></pre></details>')
  document.body.append(dialog)
  const $=s=>dialog.querySelector(s)
  let offset=0,next=null,task=null,active=null,shardDigest=null,previewDigest=null,selection=new Map()
  let runDigest=null
  let graphRevision=0
  const graphReads=new Map()
  function invalidateGraphReads(){
    graphRevision++
    for(const controller of graphReads.values())controller.abort()
    graphReads.clear()
    rtBinding=null
    $('[data-rt-bind-next]').disabled=true
  }
  let evidenceRequest=null
  let negativeRequest=null
  let passDigest=null
  let cmpRequest=null,cmpOffset=0,cmpTotal=0
  let referenceDigest=null
  let graphPreview=null, graphSpec=null, graphDigest=null, graphEdge=null, graphReview=null, graphOffset=0, exploreOffset=0, exploreRun=null, rebase=null, scanReview=null
  async function graphRequest(operation,payload){
    const actor=$('[data-run-actor]').value.trim(),reason=$('[data-run-reason]').value.trim()
    if(!task||!runDigest||!actor||!reason)throw Error('実行台帳の状態取得、担当、理由が必要です')
    const read=operation.endsWith('-preview')||operation.endsWith('-page')||operation.endsWith('-detail')||operation.endsWith('-catalog')
    const revision=graphRevision, selected=task
    let controller
    if(read){
      graphReads.get(operation)?.abort()
      controller=new AbortController();graphReads.set(operation,controller)
    }
    try{
    const res=await request('/api/v1/run-action',{method:'POST',signal:controller?.signal,headers:{'Content-Type':'application/json',
      'X-SAEL-Session':snapshot.session||'','X-SAEL-Confirm':'yes'},body:JSON.stringify({snapshot:snapshot.snapshotId,
      task,operation,actor,reason,shardDigest:runDigest,payload})})
    const body=await res.json()
    if(read&&(controller.signal.aborted||revision!==graphRevision||selected!==task))throw new DOMException('旧取得','AbortError')
    if(!res.ok)throw Error(body.message||'グラフ処理に失敗しました')
    return body.data
    }finally{if(controller&&graphReads.get(operation)===controller)graphReads.delete(operation)}
  }
  mountChangeImpactPanel(dialog.querySelector('[data-ch-op]').closest('details'),graphRequest,{openRetry:async plan=>{
    const input=dialog.querySelector('[data-rt-change-id]')
    input.closest('details').open=true
    input.value=plan;input.dispatchEvent(new Event('input'))
    input.focus()
    await rtBind()
  }})
  const cgVal=k=>$('[data-cg-'+k+']').value.trim()
  const cgShow=r=>{
    if(r.policyId)$('[data-cg-pid]').value=r.policyId
    if(r.evaluationId)$('[data-cg-eid]').value=r.evaluationId
    if(r.exceptionId)$('[data-cg-xid]').value=r.exceptionId
    const report=r.report||r.current
    if(report){
      const body=$('[data-cg-rows]');body.replaceChildren()
      for(const [id,g] of Object.entries(report.gates)){
        const tr=document.createElement('tr')
        for(const value of [id,g.status,(g.reasons||[]).join(', ')]){
          const td=document.createElement('td');td.textContent=value;tr.append(td)
        }
        tr.tabIndex=0
        const detail=()=>{$('[data-cg-detail]').textContent=JSON.stringify({id,...g},null,2)}
        tr.onclick=detail;tr.onkeydown=e=>{if(e.key==='Enter')detail()};body.append(tr)
      }
    }
    $('[data-cg-status]').textContent=r.status||r.overall||report?.overall||'取得完了'
    $('[data-cg-detail]').textContent=JSON.stringify(report?{overall:report.overall,snapshotDigest:report.snapshotDigest,manifest:r.manifest}:r,null,2)
  }
  function cgRun(key,fn){
    $('[data-cg-'+key+']').onclick=async()=>{try{await fn()}catch(e){$('[data-cg-status]').textContent=e.message}}
  }
  let cgToken=null
  function cgClear(){cgToken=null;for(const k of ['save','review','approve','xsave','xreview'])$('[data-cg-'+k+']').disabled=true}
  for(const k of ['policy','pid','eid','ex','xid'])$('[data-cg-'+k+']').oninput=cgClear
  const cgPreview=async(key,op,payload,saveKey)=>{
    cgClear();const r=await graphRequest(op,payload);cgShow(r)
    cgToken={key,payload,digest:r.previewDigest};$('[data-cg-'+saveKey+']').disabled=false
  }
  const cgSave=async(key,op)=>{
    if(!cgToken||cgToken.key!==key)throw Error('先に試算してください')
    const t=cgToken;cgClear();cgShow(await graphRequest(op,{...t.payload,previewDigest:t.digest}))
  }
  cgRun('catalog',async()=>cgShow(await graphRequest('completion-catalog',{})))
  cgRun('preview',async()=>cgPreview('policy','completion-policy-preview',JSON.parse(cgVal('policy')),'save'))
  cgRun('save',async()=>cgSave('policy','completion-policy-save'))
  cgRun('rpreview',async()=>cgPreview('review','completion-policy-review-preview',{policyId:cgVal('pid')},'review'))
  cgRun('review',async()=>cgSave('review','completion-policy-review'))
  cgRun('evaluate',async()=>cgShow(await graphRequest('completion-evaluate',{policyId:cgVal('pid')})))
  cgRun('history',async()=>cgShow(await graphRequest('completion-history',{})))
  cgRun('current',async()=>cgShow(await graphRequest('completion-current',{evaluationId:cgVal('eid')})))
  cgRun('apreview',async()=>cgPreview('approve','completion-approve-preview',{evaluationId:cgVal('eid')},'approve'))
  cgRun('approve',async()=>cgSave('approve','completion-approve'))
  cgRun('xpreview',async()=>cgPreview('exception','completion-exception-preview',{evaluationId:cgVal('eid'),exception:JSON.parse(cgVal('ex'))},'xsave'))
  cgRun('xsave',async()=>cgSave('exception','completion-exception-save'))
  cgRun('xreviewpreview',async()=>cgPreview('xreview','completion-exception-review-preview',{exceptionId:cgVal('xid')},'xreview'))
  cgRun('xreview',async()=>cgSave('xreview','completion-exception-review'))
  let rtToken=null,rtNext=null,rtReviewed=null,rtBinding=null
  const rtVal=k=>$('[data-rt-'+k+']').value.trim()
  const rtShow=r=>{
    if(r.jobId)$('[data-rt-id]').value=r.jobId
    if(r.policyId)$('[data-rt-pid]').value=r.policyId
    $('[data-rt-status]').textContent=r.state||'取得完了'
    $('[data-rt-result]').textContent=JSON.stringify(r,null,2)
    const p=r.recovery
    rtReviewed=p?r.jobId:null;rtNext=p?.nextOffset??null
    $('[data-rt-next]').disabled=rtNext===null
    $('[data-rt-recovery]').textContent=p
      ?'処理確定 '+p.committedCount+' / '+p.expectedCount+' · 残件 '+p.remainingCount+
        ' · '+p.state+' · checkpoint '+(p.checkpoint?.sequence??'なし')+
        (p.recoveryPreview?' · 復旧判定 '+p.recoveryPreview.state
          +(p.recoveryPreview.blockers.length?' · 停止理由 '+p.recoveryPreview.blockers.join(', '):'')
          +(p.recoveryPreview.waiting.length?' · 依存待ち '+p.recoveryPreview.waiting.join(', '):''):'')
        (p.problems.length?' · 要確認 '+p.problems.join(', '):'')+' · 再開時に版と依存を再検査します。'
      :r.recovery===null?'実行台帳はまだありません。':''
  }
  const rtRun=(k,fn)=>{$('[data-rt-'+k+']').onclick=async()=>{try{await fn()}catch(e){if(e.name!=='AbortError')$('[data-rt-status]').textContent=e.message}}}
  const rtClear=()=>{rtToken=null;rtNext=null;rtReviewed=null;$('[data-rt-save]').disabled=true
    $('[data-rt-next]').disabled=true;$('[data-rt-recovery]').textContent=''}
  for(const k of ['json','op','id','pid'])$('[data-rt-'+k+']').oninput=rtClear
  rtRun('catalog',async()=>rtShow(await graphRequest('retry-catalog',{})))
  rtRun('page',async()=>rtShow(await graphRequest('retry-page',{})))
  rtRun('ready',async()=>rtShow(await graphRequest('retry-ready',{})))
  rtRun('inspect',async()=>rtShow(await graphRequest('retry-detail',{jobId:rtVal('id')})))
  const rtBind=async(next=false)=>{
    const planId=rtVal('change-id')
    if(!planId)throw Error('変更影響 Plan ID を指定してください。')
    if(next&&(!rtBinding||rtBinding.planId!==planId||rtBinding.nextOffset===null))throw Error('先に対応を試算してください。')
    const r=await graphRequest('retry-change-bind-preview',{planId,...(next?{
      offset:rtBinding.nextOffset,manifestDigest:rtBinding.manifestDigest}:{})})
    if(rtVal('change-id')!==planId)return
    rtBinding=r;rtShow(r);$('[data-rt-bind-next]').disabled=r.nextOffset===null
    $('[data-rt-recovery]').textContent='対応候補の確認です。旧PASSは継承されません。'
  }
  $('[data-rt-change-id]').oninput=()=>{
    graphReads.get('retry-change-bind-preview')?.abort()
    rtBinding=null;$('[data-rt-bind-next]').disabled=true
  }
  rtRun('bind',async()=>rtBind())
  rtRun('bind-next',async()=>rtBind(true))
  rtRun('next',async()=>{
    if(rtNext!==null)rtShow(await graphRequest('retry-detail',{jobId:rtVal('id'),offset:rtNext}))
  })
  rtRun('preview',async()=>{
    rtClear();const op=rtVal('op'), data=JSON.parse(rtVal('json'))
    const payload=op==='review'?{policyId:rtVal('pid')}:data
    const r=await graphRequest('retry-'+(op==='review'?'policy-review':op)+'-preview',payload)
    rtShow(r);if(!r.previewDigest)return
    rtToken={op,payload,digest:r.previewDigest};$('[data-rt-save]').disabled=false
  })
  rtRun('save',async()=>{
    if(!rtToken)throw Error('先に試算してください')
    const t=rtToken;rtClear()
    const payload=t.op==='policy'?{policy:t.payload}:t.op==='plan'?{plan:t.payload}:t.payload
    rtShow(await graphRequest('retry-'+(t.op==='review'?'policy-review':t.op+'-save'),
      {...payload,previewDigest:t.digest}))
  })
  rtRun('exec',async()=>{
    const op=rtVal('action'), data=JSON.parse(rtVal('json'))
    if(op==='recover'&&rtReviewed!==rtVal('id'))throw Error('先に再開範囲を確認してください。')
    rtShow(await graphRequest('retry-'+op,{...data,jobId:rtVal('id')}))
  })
  $('[data-ch-run]').onclick=async()=>{
    try{
      const op=$('[data-ch-op]').value, data=JSON.parse($('[data-ch-json]').value)
      const r=await graphRequest('change-'+op,{...data,planId:$('[data-ch-id]').value.trim()||undefined})
      if(r.planId)$('[data-ch-id]').value=r.planId
      $('[data-ch-status]').textContent=r.state||'取得完了'
      $('[data-ch-result]').textContent=JSON.stringify(r,null,2)
      if(op==='page'){
        const list=$('[data-ch-list]');list.replaceChildren()
        for(const item of r.items){
          const b=document.createElement('button');b.textContent=item.sourceId+' · '+item.state
          b.onclick=async()=>{
            try{
              const d=await graphRequest('change-detail',{planId:$('[data-ch-id]').value.trim(),sourceId:item.sourceId})
              const left=d.change.before[0]?.text||'',right=d.change.after[0]?.text||''
              let start=0,end=0
              while(start<left.length&&start<right.length&&left[start]===right[start])start++
              while(end<left.length-start&&end<right.length-start&&left[left.length-1-end]===right[right.length-1-end])end++
              for(const side of ['before','after']){
                const pane=$('[data-ch-'+side+']');pane.replaceChildren()
                for(const x of d.change[side]){
                  const title=document.createElement('strong');title.textContent=x.occurrenceId+' · '+x.locator+'\n'
                  const text=x.text??'原文取得不可',part=document.createElement('span')
                  if(d.change.before.length===1&&d.change.after.length===1&&x.text!=null){
                    const mark=document.createElement('mark')
                    mark.textContent=text.slice(start,text.length-end)
                    part.append(document.createTextNode(text.slice(0,start)),mark,document.createTextNode(text.slice(text.length-end)))
                  }else part.textContent=text
                  pane.append(title,part,document.createTextNode(x.truncated?'\n[表示上限]\n':'\n'))
                }
              }
              $('[data-ch-result]').textContent=JSON.stringify(d.change.kinds,null,2)
            }catch(e){$('[data-ch-status]').textContent=e.message}
          };list.append(b)
        }
      }
    }catch(e){$('[data-ch-status]').textContent=e.message}
  }
  let evToken=null
  const evVal=k=>$('[data-eval-'+k+']').value.trim()
  const evClear=()=>{evToken=null;for(const k of ['save','review'])$('[data-eval-'+k+']').disabled=true}
  for(const k of ['kind','json','id'])$('[data-eval-'+k+']').oninput=evClear
  const evShow=r=>{
    if(r.id)$('[data-eval-id]').value=r.id
    if(r.reportId)$('[data-eval-id]').value=r.reportId
    const metrics=r.report?.metrics
    const comparison=$('[data-eval-comparison]');comparison.replaceChildren()
    for(const g of r.groups||[]){
      const row=document.createElement('p'),rec=g.metrics['EVAL-001'],prec=g.metrics['EVAL-002']
      row.textContent=g.configuration.variant+' · '+g.configuration.modelProfile+' · '+g.runs+' run · '
      for(const [label,m] of [['Recall',rec],['Precision',prec]]){
        const tag=document.createElement('span');tag.textContent=label+' '+(m.mean==null?'—':(100*m.mean).toFixed(1)+'%')+' · '
        row.append(tag)
      };comparison.append(row)
    }
    const body=$('[data-eval-metrics]');body.replaceChildren()
    if(metrics)for(const [id,m] of Object.entries(metrics)){
      const tr=document.createElement('tr'),v=document.createElement('td')
      for(const x of [id]){const td=document.createElement('td');td.textContent=x;tr.append(td)}
      if(m.value!=null){const bar=document.createElement('progress');bar.max=1;bar.value=m.value;v.append(bar,' '+(100*m.value).toFixed(1)+'%')}
      else v.textContent='—'
      tr.append(v)
      for(const x of [(m.numerator??'—')+' / '+(m.denominator??'—'),m.state]){
        const td=document.createElement('td');td.textContent=x;tr.append(td)
      };body.append(tr)
    }
    $('[data-eval-status]').textContent='取得完了'
    $('[data-eval-result]').textContent=JSON.stringify(r,null,2)
  }
  const evRun=(k,fn)=>{$('[data-eval-'+k+']').onclick=async()=>{try{await fn()}catch(e){$('[data-eval-status]').textContent=e.message}}}
  evRun('preview',async()=>{
    evClear();const kind=evVal('kind'),data=JSON.parse(evVal('json'))
    const r=await graphRequest('eval-'+kind+'-preview',data);evShow(r)
    evToken={kind,data,digest:r.previewDigest};$('[data-eval-save]').disabled=false
  })
  evRun('save',async()=>{
    if(!evToken)throw Error('先に試算してください')
    const t=evToken;evClear();evShow(await graphRequest('eval-'+t.kind+'-save',{body:t.data,previewDigest:t.digest}))
  })
  evRun('rpreview',async()=>{
    evClear();const data={kind:evVal('kind'),id:evVal('id')}
    const r=await graphRequest('eval-review-preview',data);evShow(r)
    evToken={data,digest:r.previewDigest};$('[data-eval-review]').disabled=false
  })
  evRun('review',async()=>{
    if(!evToken)throw Error('先に審査試算してください')
    const t=evToken;evClear();evShow(await graphRequest('eval-review',{...t.data,previewDigest:t.digest}))
  })
  evRun('run',async()=>{
    const op=evVal('action'),data=JSON.parse(evVal('json'))
    evShow(await graphRequest('eval-'+op,data))
  })
  $('[data-gd-run]').onclick=async()=>{
    try{
      const op=$('[data-gd-op]').value,data=JSON.parse($('[data-gd-json]').value)
      const r=await graphRequest('golden-'+op,{...data,draftId:$('[data-gd-id]').value.trim()||undefined})
      if(r.draftId)$('[data-gd-id]').value=r.draftId
      if(r.previewDigest){
        data.previewDigest=r.previewDigest;$('[data-gd-json]').value=JSON.stringify(data,null,2)
      }
      $('[data-gd-status]').textContent=r.state||'取得完了'
      if(r.case){
        $('[data-gd-source]').textContent=r.sourceText??r.case.source.path
        $('[data-gd-gold]').textContent=JSON.stringify({objects:r.case.objects,annotation:r.annotation,decision:r.decision},null,2)
      }
      $('[data-gd-result]').textContent=JSON.stringify(r.case?{caseId:r.case.caseId}:r,null,2)
    }catch(e){$('[data-gd-status]').textContent=e.message}
  }
  let muPreview=null
  for(const k of ['plan','id','json','op'])$('[data-mu-'+k+']').oninput=()=>{muPreview=null}
  $('[data-mu-run]').onclick=async()=>{
    try{
      const op=$('[data-mu-op]').value,data=JSON.parse($('[data-mu-json]').value)
      const payload={...data,planId:$('[data-mu-plan]').value.trim()||undefined,
        mutationId:$('[data-mu-id]').value.trim()||undefined}
      if(op==='plan'){
        if(muPreview){payload.previewDigest=muPreview;muPreview=null}
        const r=await graphRequest('mutation-plan',payload)
        if(r.previewDigest){muPreview=r.previewDigest;$('[data-mu-status]').textContent='試算済み。再実行で保存します'}
        else{$('[data-mu-status]').textContent='保存完了';$('[data-mu-plan]').value=r.planId}
        $('[data-mu-result]').textContent=JSON.stringify(r,null,2);return
      }
      const r=await graphRequest('mutation-'+op,payload)
      if(r.previewDigest){data.previewDigest=r.previewDigest;$('[data-mu-json]').value=JSON.stringify(data,null,2)}
      if(r.before!==undefined)$('[data-mu-before]').textContent=r.before
      if(r.after!==undefined)$('[data-mu-after]').textContent=r.after
      $('[data-mu-status]').textContent='取得完了'
      $('[data-mu-result]').textContent=JSON.stringify(r,null,2)
    }catch(e){$('[data-mu-status]').textContent=e.message}
  }
  const covId=()=> $('[data-cov-id]').value.trim()
  function covRun(selector,fn){$(selector).onclick=async()=>{try{await fn()}catch(e){$('[data-cov-status]').textContent=e.message}}}
  function covShow(r){
    if(r.snapshotId)$('[data-cov-id]').value=r.snapshotId
    $('[data-cov-status]').textContent=`${r.status||'集計'} · ${r.state||''} · ${r.cursor??''} / ${r.total??'不明'}`
    $('[data-cov-result]').textContent=JSON.stringify(r.stats||r.whole||r,null,2)
  }
  covRun('[data-cov-catalog]',async()=>{
    const r=await graphRequest('coverage-catalog',{})
    const family=$('[data-cov-family]'),axis=$('[data-cov-axis]');family.replaceChildren();axis.replaceChildren()
    for(const f of r.families)family.add(new Option(f.id+' '+f.name,f.id))
    for(const a of r.axes)axis.add(new Option(a,a))
  })
  covRun('[data-cov-start]',async()=>covShow(await graphRequest('coverage-start',{
    family:$('[data-cov-family]').value,axis:$('[data-cov-axis]').value,
    selection:JSON.parse($('[data-cov-selection]').value)})))
  for(const [selector,op] of [['[data-cov-step]','coverage-advance'],['[data-cov-cancel]','coverage-cancel'],
    ['[data-cov-resume]','coverage-resume'],['[data-cov-refresh]','coverage-refresh']])
    covRun(selector,async()=>covShow(await graphRequest(op,{snapshotId:covId()})))
  covRun('[data-cov-page]',async()=>{
    const r=await graphRequest('coverage-page',{snapshotId:covId(),view:$('[data-cov-view]').value,
      offset:Number($('[data-cov-offset]').value),axis:$('[data-cov-axis]').value,
      historyBinding:$('[data-cov-binding]').value.trim()||undefined})
    covShow(r);const body=$('[data-cov-rows]');body.replaceChildren()
    for(const x of r.items){const tr=document.createElement('tr')
      for(const v of [x.id,x.processed,x.defined,x.approved,x.refs.join(', ')]){const td=document.createElement('td');td.textContent=String(v);tr.append(td)}
      body.append(tr)
    }
  })
  covRun('[data-cov-groups]',async()=>covShow(await graphRequest('coverage-groups',{
    snapshotId:covId(),offset:Number($('[data-cov-offset]').value)})))
  covRun('[data-cov-verify]',async()=>covShow(await graphRequest('coverage-verify',{snapshotId:covId()})))
  covRun('[data-cov-history]',async()=>covShow(await graphRequest('coverage-history',{})))
  covRun('[data-cov-compare]',async()=>covShow(await graphRequest('coverage-compare',{
    snapshotId:covId(),otherSnapshotId:$('[data-cov-other]').value.trim(),otherBinding:$('[data-cov-binding]').value.trim()||undefined})))
  let fndCommand=null,fndToken=null,fndHistoryNext=null
  function fndRun(selector,fn){$(selector).onclick=async()=>{try{await fn()}catch(e){$('[data-fnd-result]').textContent=e.message}}}
  const fndShow=r=>$('[data-fnd-result]').textContent=JSON.stringify(r,null,2)
  async function fndDetail(id,after=0){
    const r=await graphRequest('finding-detail',{findingId:id,after})
    fndHistoryNext=r.historyNext;$('[data-fnd-history-next]').disabled=fndHistoryNext===null
    $('[data-fnd-id]').value=id;$('[data-fnd-detail-view]').textContent=JSON.stringify(r,null,2)
  }
  fndRun('[data-fnd-page]',async()=>{
    const r=await graphRequest('finding-page',{offset:Number($('[data-fnd-offset]').value)})
    const body=$('[data-fnd-rows]');body.replaceChildren()
    for(const f of r.items){const tr=document.createElement('tr')
      for(const v of [f.id,f.status,f.target,f.rootCause||'未確定']){const td=document.createElement('td');td.textContent=v;tr.append(td)}
      tr.onclick=()=>fndDetail(f.id).catch(e=>fndShow(e.message));body.append(tr)
    }fndShow({total:r.total})
  })
  fndRun('[data-fnd-prior]',async()=>fndShow(await graphRequest('finding-prior',{})))
  fndRun('[data-fnd-stats]',async()=>fndShow(await graphRequest('finding-stats',{})))
  fndRun('[data-fnd-similar]',async()=>fndShow(await graphRequest('finding-similar',{findingId:$('[data-fnd-id]').value.trim()})))
  fndRun('[data-fnd-detail]',async()=>fndDetail($('[data-fnd-id]').value.trim()))
  fndRun('[data-fnd-history-next]',async()=>fndDetail($('[data-fnd-id]').value.trim(),fndHistoryNext))
  fndRun('[data-fnd-source]',async()=>fndShow(await graphRequest('finding-source',JSON.parse($('[data-fnd-command]').value))))
  fndRun('[data-fnd-preview]',async()=>{
    fndCommand=JSON.parse($('[data-fnd-command]').value)
    const r=await graphRequest('finding-preview',{command:fndCommand});fndToken=r.previewDigest
    $('[data-fnd-apply]').disabled=false;fndShow(r)
  })
  fndRun('[data-fnd-apply]',async()=>{
    fndShow(await graphRequest('finding-apply',{command:fndCommand,previewDigest:fndToken}))
    $('[data-fnd-apply]').disabled=true
  })
  $('[data-fnd-command]').oninput=()=>{$('[data-fnd-apply]').disabled=true}
  let fmSpec=null,fmPreview=null,fmApproval=null,fmIndex=null
  const fmDigest=()=> $('[data-fm-digest]').value.trim()
  function fmRun(selector,fn){$(selector).onclick=async()=>{try{await fn()}catch(e){$('[data-fm-status]').textContent=e.message}}}
  function fmPageRender(r){
    $('[data-fm-status]').textContent=`実行 ${r.completed} / ${r.total}`
    const body=$('[data-fm-rows]');body.replaceChildren()
    for(const o of r.items){
      const tr=document.createElement('tr')
      for(const v of [o.id,o.result,o.interpretation||'未判定']){
        const td=document.createElement('td');td.textContent=v;tr.append(td)
      }
      tr.tabIndex=0
      const select=async()=>{try{
        const d=await graphRequest('formal-detail',{modelDigest:fmDigest(),index:o.index})
        fmIndex=o.index;$('[data-fm-retry]').disabled=!d.result||['SAT','UNSAT'].includes(d.result.result)
        $('[data-fm-diagnose]').disabled=!d.result||d.obligation.mode==='BMC'||d.obligation.kind==='REPLAY'
        const refs=d.obligation.evidenceRefs||[]
        $('[data-fm-source]').textContent=JSON.stringify({obligation:d.obligation,evidence:refs.map(k=>d.evidence[k])},null,2)
        const result=d.result||{};const witness=result.witness
        $('[data-fm-result]').textContent=JSON.stringify({result:{...result,smtlib:result.smtlib?'SMT-LIB available below':undefined},diagnostics:d.diagnostics},null,2)
        const trace=$('[data-fm-trace]');trace.replaceChildren()
        if(Array.isArray(witness)&&witness.length){
          const table=document.createElement('table')
          for(let i=0;i<witness.length;i++){
            const row=table.insertRow();row.insertCell().textContent='T'+i
            row.insertCell().textContent=JSON.stringify(witness[i])
          }
          trace.append(table)
        }
        if(result.smtlib){const details=document.createElement('details'),title=document.createElement('summary'),pre=document.createElement('pre')
          title.textContent='SMT-LIB';pre.textContent=result.smtlib;details.append(title,pre);trace.append(details)}
      }catch(e){$('[data-fm-status]').textContent=e.message}}
      tr.onclick=select;tr.onkeydown=e=>{if(e.key==='Enter')select()};body.append(tr)
    }
  }
  fmRun('[data-fm-preview]',async()=>{
    fmSpec=JSON.parse($('[data-fm-spec]').value)
    const r=await graphRequest('formal-preview',fmSpec);fmPreview=r.previewDigest
    $('[data-fm-save]').disabled=false;$('[data-fm-status]').textContent=JSON.stringify(r)
  })
  fmRun('[data-fm-evidence]',async()=>{
    const spec=JSON.parse($('[data-fm-spec]').value)
    const r=await graphRequest('formal-evidence-preview',{evidence:spec.evidence})
    $('[data-fm-source]').textContent=JSON.stringify(r.evidence,null,2)
    $('[data-fm-status]').textContent='原文根拠 ID を表示しました'
  })
  fmRun('[data-fm-save]',async()=>{
    const r=await graphRequest('formal-save',{spec:fmSpec,previewDigest:fmPreview})
    $('[data-fm-digest]').value=r.modelDigest;$('[data-fm-save]').disabled=true
  })
  fmRun('[data-fm-review]',async()=>{
    const r=await graphRequest('formal-approve-preview',{modelDigest:fmDigest()})
    fmApproval=r.previewDigest;$('[data-fm-approve]').disabled=false;$('[data-fm-status]').textContent=JSON.stringify(r)
  })
  fmRun('[data-fm-approve]',async()=>{
    await graphRequest('formal-approve',{modelDigest:fmDigest(),previewDigest:fmApproval})
    $('[data-fm-approve]').disabled=true;$('[data-fm-status]').textContent='承認を記録しました'
  })
  const fmOffset=()=>Number($('[data-fm-offset]').value)
  fmRun('[data-fm-run]',async()=>fmPageRender(await graphRequest('formal-run',{modelDigest:fmDigest(),offset:fmOffset()})))
  fmRun('[data-fm-page]',async()=>fmPageRender(await graphRequest('formal-page',{modelDigest:fmDigest(),offset:fmOffset()})))
  fmRun('[data-fm-retry]',async()=>{
    const r=await graphRequest('formal-retry',{modelDigest:fmDigest(),index:fmIndex})
    $('[data-fm-retry]').disabled=true;fmPageRender(r)
  })
  fmRun('[data-fm-diagnose]',async()=>{
    await graphRequest('formal-diagnose',{modelDigest:fmDigest(),index:fmIndex})
    const d=await graphRequest('formal-detail',{modelDigest:fmDigest(),index:fmIndex})
    $('[data-fm-result]').textContent=JSON.stringify(d.diagnostics,null,2)
  })
  let seqSpec=null,seqToken=null,seqApproval=null,seqSelected=null,seqRequest=0,seqGenerating=false
  const sequenceCursors=new Map()
  const seqDigest=()=> $('[data-seq-digest]').value.trim()
  function seqRun(selector,fn){$(selector).onclick=async()=>{try{
    const r=await fn();if(r)$('[data-seq-result]').textContent=JSON.stringify(r,null,2)
  }catch(e){$('[data-seq-result]').textContent=e.message}}}
  seqRun('[data-seq-preview]',async()=>{
    seqSpec=JSON.parse($('[data-seq-spec]').value);const r=await graphRequest('sequence-preview',seqSpec)
    seqToken=r.previewDigest;$('[data-seq-save]').disabled=false;return r
  })
  seqRun('[data-seq-save]',async()=>{
    const r=await graphRequest('sequence-save',{spec:seqSpec,previewDigest:seqToken})
    $('[data-seq-digest]').value=r.specDigest;$('[data-seq-save]').disabled=true;return r
  })
  seqRun('[data-seq-approve-preview]',async()=>{
    const r=await graphRequest('sequence-approve-preview',{specDigest:seqDigest()})
    seqApproval=r.previewDigest;$('[data-seq-approve]').disabled=false;return r
  })
  seqRun('[data-seq-approve]',async()=>{
    const r=await graphRequest('sequence-approve',{specDigest:seqDigest(),previewDigest:seqApproval})
    $('[data-seq-approve]').disabled=true;return r
  })
  async function seqDetail(index){
    const requestId=++seqRequest
    const data=await graphRequest('sequence-detail',{specDigest:seqDigest(),index});if(requestId!==seqRequest)return null;seqSelected=index
    const wave=$('[data-seq-wave]'),obs=$('[data-seq-observations]');wave.replaceChildren();obs.replaceChildren()
    const seq=data.sequence,groups=new Map()
    for(const [i,e] of seq.events.entries()){const key=e.clockDomain||'時刻領域不明';if(!groups.has(key))groups.set(key,[]);groups.get(key).push({...e,index:i})}
    const ns='http://www.w3.org/2000/svg'
    const svgEl=(tag,attrs,text)=>{const el=document.createElementNS(ns,tag);for(const [k,v] of Object.entries(attrs))el.setAttribute(k,String(v));if(text!==undefined)el.textContent=text;return el}
    let eventRequest=0
    function evidenceButton(ref,local){const ev=local.evidence[ref];if(!ev)return
      const b=document.createElement('button');b.textContent=`原文 ${ref}`;b.title=ev.quote
      b.onclick=()=>{const s=ev.sourceLocator;if(![s?.startLine,s?.startColumn,s?.endLine,s?.endColumn].every(Number.isSafeInteger))return
        dialog.close();window.dispatchEvent(new CustomEvent('sael:source-jump',{detail:{artifact:ev.artifactId,hash:ev.sourceHash,span:s}}))};obs.append(b)}
    async function showEvent(i){const token=++eventRequest
      try{const local=i===0?data:await graphRequest('sequence-detail',{specDigest:seqDigest(),index,eventIndex:i})
        if(token!==eventRequest||requestId!==seqRequest)return
        obs.replaceChildren();const h=document.createElement('strong');h.textContent=`イベント ${i+1} · ${seq.events[i].kind}`;obs.append(h)
        for(const ref of local.eventEvidence[String(i)]||[])evidenceButton(ref,local)
        for(const o of local.sequence.observations){const p=document.createElement('p');p.textContent=`${o.target} · ${o.definitionState} · ${o.expectedValue===null?'未定義':JSON.stringify(o.expectedValue)}`;obs.append(p)
          for(const ref of o.evidenceRefs)evidenceButton(ref,local)
        }
        for(const c of local.sequence.orderingChecks||[]){const p=document.createElement('p');p.textContent=`${c.constraintId} · ${c.role} · ${c.status}`;obs.append(p)
          if(c.missingResponseCandidate){const detail=document.createElement('p');detail.textContent='応答不足候補'+
            (c.missingTransactionIds?.length?' · Transaction: '+c.missingTransactionIds.join(', '):'');obs.append(detail)}
          for(const ref of c.evidenceRefs)evidenceButton(ref,local)}
      }catch(e){if(token===eventRequest)obs.textContent=e.message}
    }
    for(const [domain,events] of groups){const title=document.createElement('p');title.textContent=domain+' · 刺激候補';wave.append(title)
      const timed=events.filter(e=>e.cycle!==null&&e.cycle!==undefined)
      if(timed.length){const min=Math.min(...timed.map(e=>e.cycle)),max=Math.max(...timed.map(e=>e.cycle+(e.shape==='PULSE'?e.durationCycles:0)))
        const svg=svgEl('svg',{width:760,height:Math.max(38,timed.length*26+12),role:'img','aria-label':domain+' 刺激候補'})
        for(const [lane,e] of timed.entries()){const y=20+lane*26,x=180+(e.cycle-min)/Math.max(1,max-min)*540
          svg.append(svgEl('text',{x:4,y:y+4,fill:'currentColor','font-size':12},e.kind),svgEl('line',{x1:175,y1:y,x2:740,y2:y,stroke:'currentColor',opacity:.25}))
          if(e.shape==='PULSE'){const width=Math.max(2,e.durationCycles/Math.max(1,max-min)*540)
            svg.append(svgEl('rect',{x,y:y-8,width,height:8,fill:'#3985bf',opacity:.65}))}
          const marker=svgEl('circle',{cx:x,cy:y,r:6,fill:'#3985bf',tabindex:0,role:'button','aria-label':`${e.kind} cycle ${e.cycle}`})
          marker.addEventListener('click',()=>showEvent(e.index));marker.addEventListener('keydown',ev=>{if(ev.key==='Enter'||ev.key===' '){ev.preventDefault();showEvent(e.index)}})
          svg.append(marker,svgEl('text',{x:Math.min(x+8,705),y:y-5,fill:'currentColor','font-size':10},
            `${e.cycle}${e.shape==='LEVEL'?' = '+JSON.stringify(e.value):''}`))}wave.append(svg)}
      for(const e of events.filter(e=>e.cycle===null||e.cycle===undefined)){const b=document.createElement('button');b.textContent=`${e.kind} · 時刻未確定`;b.onclick=()=>showEvent(e.index);wave.append(b)}
    }
    if(seq.events.length)showEvent(0)
    return {sequenceId:seq.sequenceId,details:seq.details,reachability:seq.reachability,orderingChecks:seq.orderingChecks}
  }
  function seqRender(r){const body=$('[data-seq-rows]');++seqRequest;body.replaceChildren()
    sequenceCursors.set(seqDigest(),r.cursor)
    while(sequenceCursors.size>32)sequenceCursors.delete(sequenceCursors.keys().next().value)
    if(!r.rows.some(row=>row.index===seqSelected)){$('[data-seq-wave]').replaceChildren();$('[data-seq-observations]').replaceChildren()}
    for(const row of r.rows){const tr=document.createElement('tr'),a=document.createElement('td'),b=document.createElement('td'),pick=document.createElement('button')
      pick.textContent=row.index;pick.onclick=()=>seqDetail(row.index).then(v=>{$('[data-seq-result]').textContent=JSON.stringify(v,null,2)}).catch(e=>{$('[data-seq-result]').textContent=e.message})
      a.append(pick);b.textContent=JSON.stringify(row.observationCounts);tr.append(a,b);body.append(tr)
      if(seqSelected===row.index)pick.click()}
    const unassessed=(r.perspectives||[]).filter(p=>p.generationStatus==='UNASSESSED').length
    $('[data-seq-count]').textContent=`${r.status} · ${r.cursor} / ${r.total??'未知'} · 到達性 ${r.reachability} · 未判定観点 ${unassessed}`
    return {runId:r.runId,frontier:r.frontier,observationCounts:r.observationCounts,
      orderingCounts:r.orderingCounts,perspectives:r.perspectives}
  }
  async function seqPage(){
    const digest=seqDigest(),r=await graphRequest('sequence-page',{specDigest:digest,offset:$('[data-seq-offset]').value})
    return digest===seqDigest()?seqRender(r):null
  }
  seqRun('[data-seq-generate]',async()=>{
    if(seqGenerating)return null
    const digest=seqDigest(),button=$('[data-seq-generate]')
    seqGenerating=true;button.disabled=true
    try{
      const cursor=sequenceCursors.get(digest)??(await graphRequest('sequence-page',{specDigest:digest,progressOnly:true})).cursor
      const r=await graphRequest('sequence-generate',{specDigest:digest,size:50,expectedCursor:cursor})
      if(digest!==seqDigest())return null
      $('[data-seq-offset]').value='0';return seqRender(r)
    }catch(error){sequenceCursors.delete(digest);throw error}
    finally{seqGenerating=false;button.disabled=false}
  })
  seqRun('[data-seq-page]',seqPage)
  function seqMove(n){const el=$('[data-seq-offset]');let v=BigInt(el.value||'0')+BigInt(n);el.value=String(v<0n?0n:v);return seqPage()}
  seqRun('[data-seq-prev]',()=>seqMove(-20));seqRun('[data-seq-next]',()=>seqMove(20))
  let combSpec=null,combToken=null,combDigest=null,combApproval=null,combSelected=null,combTargetOffset=0
  const combinationCursors=new Map()
  let combGenerating=false
  const currentCombDigest=()=> $('[data-comb-digest]').value.trim()
  function combRun(selector,fn){$(selector).onclick=async()=>{try{
    const r=await fn();$('[data-comb-result]').textContent=JSON.stringify(r,null,2)
  }catch(e){$('[data-comb-result]').textContent=e.message}}}
  combRun('[data-comb-groups]',()=>graphRequest('combination-graph-groups',{}))
  combRun('[data-comb-spec-page]',()=>graphRequest('combination-spec-page',{specDigest:currentCombDigest(),
    section:$('[data-comb-section]').value,offset:Number($('[data-comb-spec-offset]').value),limit:50}))
  combRun('[data-comb-preview]',async()=>{
    combSpec=JSON.parse($('[data-comb-spec]').value);const r=await graphRequest('combination-preview',combSpec)
    combToken=r.previewDigest;$('[data-comb-save]').disabled=false;return r
  })
  combRun('[data-comb-save]',async()=>{
    const r=await graphRequest('combination-save',{spec:combSpec,previewDigest:combToken})
    combDigest=r.specDigest;$('[data-comb-digest]').value=combDigest;combApproval=null;$('[data-comb-save]').disabled=true;return r
  })
  combRun('[data-comb-approve-preview]',async()=>{
    const r=await graphRequest('combination-approve-preview',{specDigest:currentCombDigest()})
    combApproval=r.previewDigest;$('[data-comb-approve]').disabled=false;return r
  })
  combRun('[data-comb-approve]',async()=>{
    const r=await graphRequest('combination-approve',{specDigest:currentCombDigest(),previewDigest:combApproval})
    $('[data-comb-approve]').disabled=true;return r
  })
  function renderComb(r){
    combinationCursors.set(currentCombDigest(),r.cursor)
    while(combinationCursors.size>32)combinationCursors.delete(combinationCursors.keys().next().value)
    const head=$('[data-comb-head]'),body=$('[data-comb-rows]'),detail=$('[data-comb-evidence]')
    renderCombinationRows({head,body,detail},r,{selected:combSelected,onSelect:index=>{combSelected=index},
      onSourceJump:detail=>{dialog.close();window.dispatchEvent(new CustomEvent('sael:source-jump',{detail}))}})
    $('[data-comb-count]').textContent=`${r.status} · 生成 ${r.cursor} / ${r.total} · 表示対象 ${r.filteredTotal} · ${r.mode} · 出力列 ${r.targetOffset+1}–${r.targetOffset+r.targets.length} / ${r.targetTotal}`
    combTargetOffset=r.targetOffset;$('[data-comb-target-prev]').disabled=combTargetOffset===0
    $('[data-comb-target-next]').disabled=combTargetOffset+r.targets.length>=r.targetTotal
    $('[data-comb-resume]').disabled=!r.frontierCount||!['SYMBOLIC','CONDITION_PARTITION'].includes(r.mode)
    return {runId:r.runId,coverageBasis:r.coverageBasis,frontierCount:r.frontierCount,
      outputDefinitionCounts:r.outputDefinitionCounts,graphCurrent:r.graphCurrent}
  }
  async function combPage(){
    const digest=currentCombDigest(),r=await graphRequest('combination-page',{
      specDigest:digest,offset:$('[data-comb-offset]').value,state:$('[data-comb-state]').value||undefined,limit:50,
      targetOffset:combTargetOffset,targetLimit:32})
    return digest===currentCombDigest()?renderComb(r):null
  }
  combRun('[data-comb-generate]',async()=>{
    if(combGenerating)return null
    const digest=currentCombDigest(),button=$('[data-comb-generate]')
    combGenerating=true;button.disabled=true
    try{
      const cursor=combinationCursors.get(digest)??(await graphRequest('combination-page',{specDigest:digest,progressOnly:true})).cursor
      const r=await graphRequest('combination-generate',{specDigest:digest,size:100,limit:50,
        expectedCursor:cursor})
      if(digest!==currentCombDigest())return null
      $('[data-comb-offset]').value='0';$('[data-comb-state]').value='';combTargetOffset=0;return renderComb(r)
    }catch(error){combinationCursors.delete(digest);throw error}
    finally{combGenerating=false;button.disabled=false}
  })
  combRun('[data-comb-page]',combPage)
  function moveComb(delta){const input=$('[data-comb-offset]');let n=BigInt(input.value||'0')+BigInt(delta);input.value=String(n<0n?0n:n);return combPage()}
  combRun('[data-comb-prev]',()=>moveComb(-50))
  combRun('[data-comb-next]',()=>moveComb(50))
  combRun('[data-comb-target-prev]',()=>{combTargetOffset=Math.max(0,combTargetOffset-32);return combPage()})
  combRun('[data-comb-target-next]',()=>{combTargetOffset+=32;return combPage()})
  $('[data-comb-state]').onchange=()=>{$('[data-comb-offset]').value='0'}
  combRun('[data-comb-frontier]',()=>graphRequest('combination-frontier-page',{specDigest:currentCombDigest(),offset:$('[data-comb-offset]').value}))
  combRun('[data-comb-resume]',async()=>{
    const digest=currentCombDigest(), offset=$('[data-comb-offset]').value
    const page=await graphRequest('combination-frontier-page',{specDigest:digest,offset})
    if(digest!==currentCombDigest()||!page.frontier.length)return null
    const r=await graphRequest('combination-frontier-resume',{specDigest:digest,
      frontierIndex:Number(offset),frontierDigest:page.frontierDigest})
    if(digest!==currentCombDigest())return null
    return renderComb(r)
  })
  function graphRun(selector,fn){$(selector).onclick=async()=>{try{
    const data=await fn();if(data) $('[data-graph-result]').textContent=JSON.stringify(data,null,2)
  }catch(e){$('[data-graph-result]').textContent=e.message}}}
  graphRun('[data-graph-atoms]',async()=>{
    const r=await graphRequest('graph-from-atoms',{runId:$('[data-graph-run-id]').value.trim()})
    $('[data-graph-spec]').value=JSON.stringify(r.graph,null,2)
    graphPreview=null;$('[data-graph-save]').disabled=true;return {unresolved:r.unresolved}
  })
  graphRun('[data-graph-preview]',async()=>{
    graphSpec=JSON.parse($('[data-graph-spec]').value);const r=await graphRequest('graph-preview',graphSpec)
    graphPreview=r.previewDigest;$('[data-graph-save]').disabled=false;return r
  })
  graphRun('[data-graph-save]',async()=>{
    const r=await graphRequest('graph-save',{graph:graphSpec,previewDigest:graphPreview})
    graphPreview=null;$('[data-graph-save]').disabled=true;return r
  })
  async function graphPage(){
    const version=Number($('[data-graph-version]').value)||undefined
    const r=await graphRequest('graph-page',{nodeId:$('[data-graph-node]').value.trim(),offset:graphOffset,limit:50,version})
    graphDigest=r.digest;graphEdge=null;graphReview=null;$('[data-graph-review]').disabled=true
    $('[data-graph-count]').textContent=`${r.total?graphOffset+1:0}–${Math.min(graphOffset+50,r.total)} / ${r.total}`
    $('[data-graph-prev]').disabled=graphOffset===0;$('[data-graph-next]').disabled=graphOffset+50>=r.total
    const rows=$('[data-graph-rows]');rows.replaceChildren()
    for(const e of r.edges){const tr=document.createElement('tr')
      for(const v of [e.edgeId,e.fromNodeId,e.kind,e.toNodeId,e.reviewState]){const td=document.createElement('td');td.textContent=v;tr.append(td)}
      tr.onclick=()=>{graphEdge=r.version===r.latestVersion?e.edgeId:null;graphReview=null;$('[data-graph-review]').disabled=true;
        $('[data-graph-result]').textContent=JSON.stringify({edge:e,evidence:e.evidenceRefs.map(id=>r.evidence[id])},null,2)}
      rows.append(tr)
    }return {total:r.total,digest:r.digest}
  }
  graphRun('[data-graph-page]',()=>{graphOffset=0;return graphPage()})
  graphRun('[data-graph-history]',()=>graphRequest('graph-history',{}))
  graphRun('[data-scan-preview]',async()=>{
    const p={expectedDigest:graphDigest,occurrenceId:$('[data-scan-id]').value.trim(),state:$('[data-scan-state]').value}
    const r=await graphRequest('graph-scan-preview',p);scanReview={...p,previewDigest:r.previewDigest}
    $('[data-scan-save]').disabled=false;return r
  })
  graphRun('[data-scan-save]',async()=>{
    const r=await graphRequest('graph-scan-review',scanReview);scanReview=null;graphDigest=r.digest
    $('[data-scan-save]').disabled=true;return r
  })
  graphRun('[data-graph-bindings]',()=>graphRequest('graph-bindings',{}))
  graphRun('[data-rebase-preview]',async()=>{
    const sourceBinding=$('[data-graph-binding]').value.trim()
    const r=await graphRequest('graph-rebase-preview',{sourceBinding});rebase={sourceBinding,previewDigest:r.previewDigest}
    $('[data-rebase-save]').disabled=false;return r
  })
  graphRun('[data-rebase-save]',async()=>{
    const r=await graphRequest('graph-rebase',rebase);rebase=null;$('[data-rebase-save]').disabled=true;return r
  })
  graphRun('[data-graph-prev]',()=>{graphOffset=Math.max(0,graphOffset-50);return graphPage()})
  graphRun('[data-graph-next]',()=>{graphOffset+=50;return graphPage()})
  async function exploreRunAction(resume){
    const r=await graphRequest(resume?'graph-explore-resume':'graph-explore',resume?{runId:exploreRun}:
      {policy:{maxFindings:Number($('[data-explore-max-findings]').value),maxSteps:Number($('[data-explore-max-steps]').value)}})
    exploreOffset=0;exploreRun=r.summary.runId
    $('[data-graph-resume]').disabled=!r.summary.cursor||Boolean(r.summary.cursor.reason)
    $('[data-explore-status]').textContent=r.summary.cursor?
      '未探索 · '+r.summary.cursor.phase+' / '+r.summary.cursor.index+(r.summary.cursor.reason?' · '+r.summary.cursor.reason:''):'探索区間終了'
    return r
  }
  graphRun('[data-graph-explore]',()=>exploreRunAction(false))
  graphRun('[data-graph-resume]',()=>exploreRunAction(true))
  function explorePage(delta){exploreOffset=Math.max(0,exploreOffset+delta)
    return graphRequest('graph-exploration-page',{runId:exploreRun,kind:$('[data-explore-kind]').value,offset:exploreOffset,limit:50})}
  graphRun('[data-explore-prev]',()=>explorePage(-50))
  graphRun('[data-explore-next]',()=>explorePage(50))
  $('[data-explore-kind]').onchange=()=>{exploreOffset=0}
  graphRun('[data-graph-review-preview]',async()=>{
    if(!graphEdge)throw Error('最新版の辺を選択してください')
    const params={expectedDigest:graphDigest,edgeId:graphEdge,decision:$('[data-graph-decision]').value}
    const r=await graphRequest('graph-review-preview',params);graphReview={...params,previewDigest:r.previewDigest}
    $('[data-graph-review]').disabled=false;return r
  })
  graphRun('[data-graph-review]',async()=>{
    const r=await graphRequest('graph-review',graphReview);graphReview=null;graphDigest=r.digest
    $('[data-graph-review]').disabled=true;return r
  })
  let referenceRows=[],referenceOffset=0,referenceSelection=null
  function renderReferences(){
    const rows=$('[data-ref-rows]');rows.replaceChildren()
    $('[data-ref-count]').textContent=referenceRows.length ?
      (referenceOffset+1)+'–'+Math.min(referenceOffset+50,referenceRows.length)+' / '+referenceRows.length : '0'
    for(const edge of referenceRows.slice(referenceOffset,referenceOffset+50)){
      const tr=document.createElement('tr');tr.tabIndex=0
      tr.setAttribute('aria-selected',String(referenceSelection===edge.referenceId))
      for(const value of [edge.sourceOccurrenceId,edge.mention,edge.resolutionState,edge.reviewState]){
        const td=document.createElement('td');td.textContent=value;tr.append(td)
      }
      const select=()=>{
        referenceSelection=edge.referenceId
        $('[data-ref-op]').value='reference-detail'
        $('[data-ref-payload]').value=JSON.stringify({edgeId:edge.referenceId},null,2)
        $('[data-ref-run]').click()
        for(const row of rows.children)row.setAttribute('aria-selected',String(row===tr))
      }
      tr.onclick=select;tr.onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();select()}}
      rows.append(tr)
    }
  }
  $('[data-ref-prev]').onclick=()=>{referenceOffset=Math.max(0,referenceOffset-50);renderReferences()}
  $('[data-ref-next]').onclick=()=>{if(referenceOffset+50<referenceRows.length){referenceOffset+=50;renderReferences()}}
  async function referenceAction(save){
    try{
      const actor=$('[data-run-actor]').value.trim(),reason=$('[data-run-reason]').value.trim()
      if(!task||!runDigest||!actor||!reason)throw Error('実行台帳の状態取得、担当、理由が必要です')
      const res=await request('/api/v1/run-action',{method:'POST',headers:{'Content-Type':'application/json',
        'X-SAEL-Session':snapshot.session||'','X-SAEL-Confirm':'yes'},body:JSON.stringify({
        snapshot:snapshot.snapshotId,task,operation:save?'reference-save':'reference-preview',actor,reason,
        shardDigest:runDigest,payload:save?{previewDigest:referenceDigest}:null})})
      const body=await res.json();if(!res.ok)throw Error(body.message||'参照を取得できません')
      referenceDigest=save?null:body.data.previewDigest;$('[data-ref-save]').disabled=!referenceDigest
      if(!save){
        referenceRows=body.data.edges||[];referenceOffset=0;referenceSelection=null;renderReferences()
        const c=body.data.coverage
        $('[data-ref-coverage]').textContent='分母 '+c.denominatorState+' · 発見 '+c.discovered+
          ' · 未解決 '+c.unresolved.length+' · 適用不明 '+c.unknownApplicability.length
      }
      $('[data-ref-result]').textContent=JSON.stringify(save?body.data:{previewDigest:referenceDigest,missing:body.data.missing},null,2)
    }catch(e){referenceDigest=null;$('[data-ref-save]').disabled=true;$('[data-ref-result]').textContent=e.message}
  }
  $('[data-ref-preview]').onclick=()=>referenceAction(false)
  $('[data-ref-save]').onclick=()=>referenceAction(true)
  $('[data-ref-payload]').value=JSON.stringify({occurrenceId:'',maxDepth:4},null,2)
  $('[data-ref-run]').onclick=async()=>{
    try{
      const actor=$('[data-run-actor]').value.trim(),reason=$('[data-run-reason]').value.trim()
      if(!task||!runDigest||!actor||!reason)throw Error('実行台帳の状態取得、担当、理由が必要です')
      const res=await request('/api/v1/run-action',{method:'POST',headers:{'Content-Type':'application/json',
        'X-SAEL-Session':snapshot.session||'','X-SAEL-Confirm':'yes'},body:JSON.stringify({
        snapshot:snapshot.snapshotId,task,operation:$('[data-ref-op]').value,actor,reason,shardDigest:runDigest,
        payload:JSON.parse($('[data-ref-payload]').value)})})
      const body=await res.json();if(!res.ok)throw Error(body.message||'参照を処理できません')
      if($('[data-ref-op]').value==='reference-detail'){
        const d=body.data
        $('[data-ref-source]').textContent=d.source.text??'原文を取得できません'
        $('[data-ref-target]').textContent=JSON.stringify(d.targets.length?d.targets:d.edge.external||d.edge.targetCandidates,null,2)
        $('[data-ref-op]').value='reference-review-preview'
        $('[data-ref-payload]').value=JSON.stringify({inventoryDigest:d.inventoryDigest,
          edgeId:d.edge.referenceId,changes:{}},null,2)
        $('[data-ref-result]').textContent=JSON.stringify(d.edge,null,2)
      }else $('[data-ref-result]').textContent=JSON.stringify(body.data,null,2)
    }catch(e){$('[data-ref-result]').textContent=e.message}
  }
  $('[data-gap-payload]').value=JSON.stringify({policy:{policyVersion:'1',modes:['BLIND_REVIEW','REVERSE_REVIEW'],
    perspectives:['REV-001','REV-002','REV-004']}},null,2)
  let gapPlan=null,gapOffset=0,gapTotal=0
  function gapParameters(operation,extra={}){
    $('[data-gap-op]').value=operation
    $('[data-gap-payload]').value=JSON.stringify({planId:gapPlan,...extra},null,2)
  }
  $('[data-gap-run]').onclick=async()=>{
    try{
      const actor=$('[data-run-actor]').value.trim(),reason=$('[data-run-reason]').value.trim()
      if(!task||!runDigest||!actor||!reason)throw Error('実行台帳の状態取得、担当、理由が必要です')
      const operation=$('[data-gap-op]').value,payload=JSON.parse($('[data-gap-payload]').value)
      if(operation==='gap-input'){
        $('[data-gap-source]').textContent='';$('[data-gap-compare]').textContent='';$('[data-gap-result]').textContent=''
      }
      const res=await request('/api/v1/run-action',{method:'POST',headers:{'Content-Type':'application/json',
        'X-SAEL-Session':snapshot.session||'','X-SAEL-Confirm':'yes'},body:JSON.stringify({
        snapshot:snapshot.snapshotId,task,operation,actor,reason,shardDigest:runDigest,payload})})
      const body=await res.json();if(!res.ok)throw Error(body.message||'レビュー操作に失敗しました')
      const d=body.data
      $('[data-gap-result]').textContent=JSON.stringify(d,null,2)
      if(operation==='gap-create'){gapPlan=d.id;gapParameters('gap-page',{offset:0,limit:50})}
      if(operation==='gap-page'){
        gapPlan=d.id;gapTotal=d.total;$('[data-gap-count]').textContent=(gapOffset+1)+'–'+Math.min(gapOffset+50,gapTotal)+' / '+gapTotal+(d.stale?' · 旧版':'')
        const rows=$('[data-gap-rows]');rows.replaceChildren()
        for(const ob of d.obligations){
          const tr=document.createElement('tr')
          for(const v of [ob.occurrenceId,ob.extractionPerspectiveId+' / '+ob.reviewPerspectiveId,ob.mode,ob.state]){
            const td=document.createElement('td');td.textContent=v;tr.append(td)
          }
          tr.tabIndex=0;const select=()=>gapParameters('gap-input',{obligationId:ob.reviewObligationId})
          tr.onclick=select;tr.onkeydown=e=>{if(e.key==='Enter')select()};rows.append(tr)
        }
        const findings=$('[data-gap-findings]');findings.replaceChildren()
        for(const f of d.findings){
          const button=document.createElement('button');button.textContent=f.id+' · '+f.classification+' · '+f.state
          button.onclick=()=>{
            if(f.state==='RECHECK_PENDING')gapParameters('gap-recheck',{findingId:f.id})
            else{
              const next={OPEN:'TRIAGED',TRIAGED:'FIX_PROPOSED',FIX_PROPOSED:'RECHECK_PENDING',DEFERRED:'TRIAGED',
                NEEDS_CONTEXT:'TRIAGED',REOPENED:'TRIAGED',RESOLVED:'REOPENED',REJECTED:'REOPENED',STALE:'REOPENED'}
              gapParameters('gap-transition',{findingId:f.id,state:next[f.state]||'TRIAGED',
                ...(f.state==='TRIAGED'?{fixCandidate:{statement:''}}:{})})
            }
          }
          findings.append(button)
        }
      }
      if(operation==='gap-input'){
        $('[data-gap-source]').textContent=JSON.stringify({source:d.source,context:d.context},null,2)
        $('[data-gap-compare]').textContent=JSON.stringify({requirements:d.requirements||[],mode:d.mode,inputDigest:d.inputDigest},null,2)
      }
      if(operation==='gap-recheck'||operation==='gap-negative-compare')gapParameters('gap-input',{obligationId:d.obligationId})
    }catch(e){$('[data-gap-result]').textContent=e.message}
  }
  $('[data-gap-prev]').onclick=()=>{gapOffset=Math.max(0,gapOffset-50);gapParameters('gap-page',{offset:gapOffset,limit:50});$('[data-gap-run]').click()}
  $('[data-gap-next]').onclick=()=>{if(gapOffset+50<gapTotal){gapOffset+=50;gapParameters('gap-page',{offset:gapOffset,limit:50});$('[data-gap-run]').click()}}
  let cmpSource=null,cmpSourceTicket=0
  async function cmpSourcePage(offset){
    const source=cmpSource,ticket=++cmpSourceTicket
    if(!source||!task||!runDigest)return
    const actor=$('[data-run-actor]').value.trim(),reason=$('[data-run-reason]').value.trim()
    if(!actor||!reason){$('[data-cmp-source-meta]').textContent='担当と理由を入力してください。';return}
    $('[data-cmp-source-prev]').disabled=$('[data-cmp-source-next]').disabled=true
    try{
      const res=await request('/api/v1/run-action',{method:'POST',headers:{'Content-Type':'application/json',
        'X-SAEL-Session':snapshot.session||'','X-SAEL-Confirm':'yes'},body:JSON.stringify({snapshot:snapshot.snapshotId,
          task,operation:'compare-source',actor,reason,shardDigest:runDigest,payload:{occurrenceId:source.occurrenceId,
            occurrenceDigest:source.occurrenceDigest,offset}})})
      const body=await res.json()
      if(!res.ok)throw Error(body.message||'原文を取得できません。')
      if(ticket!==cmpSourceTicket)return
      const window=body.data
      cmpSource={...source,...window}
      $('[data-cmp-source]').textContent=window.text
      $('[data-cmp-source]').scrollTop=0
      $('[data-cmp-source-meta]').textContent=[window.documentId,window.documentRevisionId,window.occurrenceId,
        '原文位置 '+window.offset].join(' · ')
    }catch(e){if(ticket===cmpSourceTicket)$('[data-cmp-source-meta]').textContent=e.message}
    finally{if(ticket===cmpSourceTicket){
      $('[data-cmp-source-prev]').disabled=!cmpSource?.offset
      $('[data-cmp-source-next]').disabled=cmpSource?.nextOffset==null
    }}
  }
  $('[data-cmp-source-prev]').onclick=()=>cmpSourcePage(Math.max(0,(cmpSource?.offset||0)-1500))
  $('[data-cmp-source-next]').onclick=()=>{if(cmpSource?.nextOffset!=null)cmpSourcePage(cmpSource.nextOffset)}
  async function cmpAction(operation){
    try{
      const actor=$('[data-run-actor]').value.trim(),reason=$('[data-run-reason]').value.trim()
      if(!task||!runDigest||!actor||!reason)throw Error('実行台帳の状態取得、担当、理由が必要です')
      let payload
      if(operation==='compare-page')payload={comparisonId:$('[data-cmp-id]').value.trim(),offset:cmpOffset,limit:50}
      else if(operation==='compare-save'||operation==='compare-review')payload=cmpRequest
      else payload={passA:$('[data-cmp-a]').value.trim(),passB:$('[data-cmp-b]').value.trim(),
        limit:Number($('[data-cmp-limit]').value),model:JSON.parse($('[data-cmp-model]').value),
        ...(operation==='compare-review-preview'?{groupId:$('[data-cmp-group]').value.trim(),
          decision:$('[data-cmp-decision]').value}:{})}
      const res=await request('/api/v1/run-action',{method:'POST',headers:{'Content-Type':'application/json',
        'X-SAEL-Session':snapshot.session||'','X-SAEL-Confirm':'yes'},
        body:JSON.stringify({snapshot:snapshot.snapshotId,task,operation,actor,reason,shardDigest:runDigest,payload})})
      const body=await res.json()
      if(!res.ok)throw Error(body.message||'比較できません')
      const d=body.data
      if(d.comparisonId)$('[data-cmp-id]').value=d.comparisonId
      if(d.groups){
        cmpSourceTicket++;cmpSource=null
        $('[data-cmp-source-meta]').textContent='比較行を選択してください。'
        $('[data-cmp-source]').textContent=''
        $('[data-cmp-source-prev]').disabled=$('[data-cmp-source-next]').disabled=true
        cmpTotal=d.total??d.groupCount??d.groups.length
        const rows=$('[data-cmp-rows]');rows.replaceChildren()
        for(const g of d.groups){
          const tr=document.createElement('tr')
          for(const v of [g.obligation,g.differences.join(', '),g.relation]){
            const td=document.createElement('td');td.textContent=v;tr.append(td)
          }
          tr.tabIndex=0
          const select=()=>{
            $('[data-cmp-group]').value=g.id
            const source=g.sourceExcerpt
            cmpSourceTicket++;cmpSource=source?{...source,offset:0}:null
            $('[data-cmp-source-prev]').disabled=true
            $('[data-cmp-source-next]').disabled=source?.nextOffset==null
            $('[data-cmp-source-meta]').textContent=source?
              [source.documentId,source.documentRevisionId,source.occurrenceId,
                source.truncated?'先頭 1500 文字を表示':''].filter(Boolean).join(' · '):'原文抜粋を取得できません。対象版を確認してください。'
            $('[data-cmp-source]').textContent=source?.text||''
            $('[data-cmp-left]').textContent=JSON.stringify(g.left||g.leftDisposition,null,2)
            $('[data-cmp-right]').textContent=JSON.stringify(g.right||g.rightDisposition,null,2)
            $('[data-cmp-formal]').textContent=JSON.stringify({pairs:g.pairs,groupFormalCheck:g.groupFormalCheck,
              leftOnly:g.leftOnly,rightOnly:g.rightOnly},null,2)
            const fields=$('[data-cmp-fields]');fields.replaceChildren()
            for(const field of ['statement','condition','effect','timing','exceptions','numeric','origin','evidence']){
              const a=JSON.stringify(g.left?.map(x=>x[field]??null)??g.leftDisposition??null)
              const b=JSON.stringify(g.right?.map(x=>x[field]??null)??g.rightDisposition??null)
              const row=document.createElement('tr')
              for(const v of [field,a,b]){
                const cell=document.createElement('td');cell.textContent=v;row.append(cell)
              }
              if(a!==b)row.setAttribute('aria-label',field+' に差分')
              fields.append(row)
            }
            const checks=(g.pairs||[]).map(p=>p.formalCheck).filter(Boolean)
            $('[data-cmp-counterexample]').textContent=checks.map(c=>c.counterexample?
              '反例 '+JSON.stringify(c.counterexample):c.status||'UNKNOWN').join(' · ')
          }
          tr.onclick=select;tr.onkeydown=e=>{if(e.key==='Enter')select()}
          rows.append(tr)
        }
      }
      $('[data-cmp-result]').textContent=JSON.stringify(d,null,2)
      if(operation==='compare-preview'||operation==='compare-review-preview'){
        cmpRequest={...payload,previewDigest:d.previewDigest}
        $('[data-cmp-save]').disabled=operation!=='compare-preview'
        $('[data-cmp-review-save]').disabled=operation!=='compare-review-preview'
      }else{
        cmpRequest=null;$('[data-cmp-save]').disabled=true;$('[data-cmp-review-save]').disabled=true
      }
    }catch(e){cmpRequest=null;$('[data-cmp-save]').disabled=true;$('[data-cmp-review-save]').disabled=true
      $('[data-cmp-result]').textContent=e.message}
  }
  for(const [button,op] of [['preview','compare-preview'],['save','compare-save'],['page','compare-page'],
    ['review-preview','compare-review-preview'],['review-save','compare-review']]){
    $('[data-cmp-'+button+']').onclick=()=>cmpAction(op)
  }
  $('[data-cmp-prev]').onclick=()=>{cmpOffset=Math.max(0,cmpOffset-50);cmpAction('compare-page')}
  $('[data-cmp-next]').onclick=()=>{if(cmpOffset+50<cmpTotal){cmpOffset+=50;cmpAction('compare-page')}}
  let passOffset=0,passTotal=0
  async function passAction(operation){
    try{
      const actor=$('[data-run-actor]').value.trim(),reason=$('[data-run-reason]').value.trim()
      if(!task||!runDigest||!actor||!reason)throw Error('実行台帳の状態取得、担当、理由が必要です')
      const sessionRef=$('[data-pass-session]').value.trim()
      const payload=operation==='pass-prepare'?{packageDigest:passDigest,...(sessionRef?{sessionRef}:{})}:
        operation==='pass-matrix'?{offset:passOffset,limit:100}:
        operation==='pass-contaminate'?{attempt:$('[data-pass-attempt]').value.trim(),evidence:$('[data-pass-evidence]').value.trim()}:null
      const res=await request('/api/v1/run-action',{method:'POST',headers:{'Content-Type':'application/json',
        'X-SAEL-Session':snapshot.session||'','X-SAEL-Confirm':'yes'},
        body:JSON.stringify({snapshot:snapshot.snapshotId,task,operation,actor,reason,shardDigest:runDigest,payload})})
      const body=await res.json()
      if(!res.ok)throw Error(body.message||'Pass を取得できません')
      const d=body.data
      const summary=$('[data-pass-summary]');summary.replaceChildren()
      if(d.passes)for(const p of d.passes){
        const row=document.createElement('p')
        row.textContent=p.passId+' · '+p.mode+' · 確定 '+p.accepted+'/'+p.expected+
          ' · 混入隔離 '+p.quarantinedAttempts+' · 外部隔離 '+p.environmentIsolation+
          ' · 独立性 '+p.cognitiveIndependence
        summary.append(row)
      }
      if(d.package)summary.textContent=d.mode+' · 入力 '+d.package.digest+' · 外部隔離 UNVERIFIED'
      if(operation==='pass-matrix'){
        passTotal=d.total
        const rows=$('[data-pass-rows]');rows.replaceChildren()
        for(const item of d.rows){
          const tr=document.createElement('tr')
          for(const v of [item.occurrenceId,item.perspectiveId,...Object.entries(item.passes).map(([p,c])=>p+': '+c.state)]){
            const td=document.createElement('td');td.textContent=v;tr.append(td)
          }
          rows.append(tr)
        }
      }
      if(operation==='pass-package')passDigest=d.package.digest
      else passDigest=null
      $('[data-pass-prepare]').disabled=!passDigest||!d.attempt
      $('[data-pass-result]').textContent=JSON.stringify(d,null,2)
    }catch(e){passDigest=null;$('[data-pass-prepare]').disabled=true;$('[data-pass-result]').textContent=e.message}
  }
  for(const op of ['overview','package','prepare','matrix','contaminate']){
    $('[data-pass-'+op+']').onclick=()=>passAction('pass-'+op)
  }
  $('[data-pass-prev]').onclick=()=>{passOffset=Math.max(0,passOffset-100);passAction('pass-matrix')}
  $('[data-pass-next]').onclick=()=>{if(passOffset+100<passTotal){passOffset+=100;passAction('pass-matrix')}}
  async function negativeAction(operation,save=false){
    try{
      const actor=$('[data-run-actor]').value.trim(),reason=$('[data-run-reason]').value.trim()
      if(!task||!runDigest||!actor||!reason)throw Error('実行台帳の状態取得、担当、理由が必要です')
      const payload=save?negativeRequest:operation==='negative-packet'?{id:$('[data-neg-id]').value.trim()}:
        operation==='negative-preview'?{command:JSON.parse($('[data-neg-command]').value)}:null
      const res=await request('/api/v1/run-action',{method:'POST',headers:{'Content-Type':'application/json',
        'X-SAEL-Session':snapshot.session||'','X-SAEL-Confirm':'yes'},
        body:JSON.stringify({snapshot:snapshot.snapshotId,task,operation:save?'negative-save':operation,
          actor,reason,shardDigest:runDigest,payload})})
      const body=await res.json()
      if(!res.ok)throw Error(body.message||'否定判定を取得できません')
      const d=body.data
      $('[data-neg-result]').textContent=JSON.stringify(d,null,2)
      if(operation==='negative-packet'){
        const view=$('[data-neg-packet-view]');view.replaceChildren()
        for(const [label,value] of [[d.perspectiveId,d.question],[d.occurrenceId,d.occurrence?.text],
          ...(d.context||[]).map(c=>['補助 '+c.occurrenceId,c.source?.text])]){
          const p=document.createElement('p');p.textContent=(label||'')+' · '+(value||'未取得');view.append(p)
        }
        if(d.occurrence){
          $('[data-neg-command]').value=JSON.stringify({kind:'propose',id:d.id,
            evidence:{E1:{occurrenceId:d.occurrenceId,locatorRef:d.occurrence.locatorRef,quote:d.occurrence.text}},
            negativeDecision:{scope:'LOCAL_OCCURRENCE',reasonCode:'NO_LOCAL_NORMATIVE_STATEMENT',
              reason:'',evidenceRefs:['E1'],searchedOccurrenceRefs:[d.occurrenceId],
              unresolvedReferenceRefs:[],applicabilityRuleRef:null}},null,2)
        }
      }
      if(d.candidates){
        const rows=$('[data-neg-rows]');rows.replaceChildren()
        for(const c of Object.values(d.candidates)){
          const tr=document.createElement('tr')
          for(const v of [c.occurrenceId,c.perspectiveId,d.entries[c.id]?.state||'PROPOSED']){
            const td=document.createElement('td');td.textContent=v;tr.append(td)
          }
          tr.tabIndex=0;const select=()=>{
            $('[data-neg-id]').value=c.id;$('[data-neg-packet-view]').replaceChildren()
            negativeRequest=null;$('[data-neg-save]').disabled=true
            for(const row of rows.children)row.setAttribute('aria-selected',String(row===tr))
          }
          tr.onclick=select;tr.onkeydown=e=>{if(e.key==='Enter')select()}
          rows.append(tr)
        }
      }
      negativeRequest=!save&&operation==='negative-preview'?{...payload,previewDigest:d.previewDigest}:null
      $('[data-neg-save]').disabled=!negativeRequest
    }catch(e){negativeRequest=null;$('[data-neg-save]').disabled=true;$('[data-neg-result]').textContent=e.message}
  }
  $('[data-neg-list]').onclick=()=>negativeAction('negative-list')
  $('[data-neg-packet]').onclick=()=>negativeAction('negative-packet')
  $('[data-neg-preview]').onclick=()=>negativeAction('negative-preview')
  $('[data-neg-save]').onclick=()=>{if(negativeRequest)negativeAction('negative-save',true)}
  $('[data-neg-command]').value=JSON.stringify({kind:'propose',id:'',evidence:{},
    negativeDecision:{scope:'LOCAL_OCCURRENCE',reasonCode:'NO_LOCAL_NORMATIVE_STATEMENT',reason:'',
      evidenceRefs:[],searchedOccurrenceRefs:[],unresolvedReferenceRefs:[],applicabilityRuleRef:null}},null,2)
  async function evidenceAction(operation,review=null,save=false,manual=null){
    try{
      const actor=$('[data-run-actor]').value.trim(),reason=$('[data-run-reason]').value.trim()
      if(!task||!runDigest||!actor||!reason)throw Error('実行台帳の状態取得、担当、理由が必要です')
      const payload=save?evidenceRequest.payload:(review?{review}:manual?{manual}:null)
      const op=save?evidenceRequest.operation:operation
      const res=await request('/api/v1/run-action',{method:'POST',headers:{'Content-Type':'application/json',
        'X-SAEL-Session':snapshot.session||'','X-SAEL-Confirm':'yes'},
        body:JSON.stringify({snapshot:snapshot.snapshotId,task,operation:op,actor,reason,shardDigest:runDigest,payload})})
      const body=await res.json()
      if(!res.ok)throw Error(body.message||'根拠台帳を取得できません')
      const d=body.data
      $('[data-ev-result]').textContent=JSON.stringify(d,null,2)
      const rows=$('[data-ev-links]');rows.replaceChildren()
      const selectLink=link=>{
        $('[data-ev-link]').value=link.linkId
        $('[data-ev-quote]').textContent=link.linkId+' · '+JSON.stringify(link.locator)+'\n'+link.quote
        $('[data-ev-comparison]').textContent=link.requirementDraftId+link.fieldPath+' ↔ '+
          link.occurrenceId+' · '+link.semanticStatus
        for(const row of rows.children)row.setAttribute('aria-selected',String(row.dataset.link===link.linkId))
      }
      for(const link of d.links||[]){
        const tr=document.createElement('tr')
        tr.dataset.link=link.linkId
        for(const value of [link.requirementDraftId+link.fieldPath,link.occurrenceId,link.semanticStatus]){
          const td=document.createElement('td');td.textContent=value;tr.append(td)
        }
        tr.tabIndex=0
        const select=()=>selectLink(link)
        tr.onclick=select;tr.onkeydown=e=>{if(e.key==='Enter')select()};rows.append(tr)
      }
      const sources=$('[data-ev-source]');sources.replaceChildren()
      const sourceIndex=d.sourceIndex||[]
      const sectionStatus=new Map((d.sections||[]).map(s=>[s.sectionId,s.status]))
      let shown=0
      function appendSources(){
      for(const sec of sourceIndex.slice(shown,shown+200)){
        const status=sectionStatus.get(sec.sectionId)
        const p=document.createElement('p'), b=document.createElement('button')
        b.textContent=status+' · '+sec.occurrenceId+' ['+sec.start+','+sec.end+')'
        b.onclick=()=>{
          const hits=(d.links||[]).filter(l=>l.documentRevisionId===sec.documentRevisionId&&
            l.occurrenceId===sec.occurrenceId&&l.locator?.start<sec.end&&l.locator?.end>sec.start)
          if(hits.length)selectLink(hits[0])
          else $('[data-ev-quote]').textContent='対応リンクなし'
        }
        p.append(b,' '+(sec.text||''));sources.append(p)
      }
      shown+=200
      if(shown<sourceIndex.length){
        const more=document.createElement('button');more.textContent='原文節をさらに表示'
        more.onclick=()=>{more.remove();appendSources()};sources.append(more)
      }
      }
      appendSources()
      if(save){evidenceRequest=null;$('[data-ev-save]').disabled=true;return}
      evidenceRequest={operation:review?'evidence-review':manual?'evidence-link':'evidence-refresh',
        payload:{...(review?{review}:{}),...(manual?{manual}:{}),previewDigest:d.previewDigest}}
      $('[data-ev-save]').disabled=false
    }catch(e){evidenceRequest=null;$('[data-ev-save]').disabled=true;$('[data-ev-result]').textContent=e.message}
  }
  $('[data-ev-preview]').onclick=()=>evidenceAction('evidence-preview')
  $('[data-ev-review]').onclick=()=>evidenceAction('evidence-review-preview',{
    linkId:$('[data-ev-link]').value.trim(),semanticStatus:$('[data-ev-status]').value})
  $('[data-ev-add]').onclick=()=>{
    try{evidenceAction('evidence-link-preview',null,false,JSON.parse($('[data-ev-manual]').value))}
    catch(e){$('[data-ev-result]').textContent=e.message}
  }
  $('[data-ev-manual]').value=JSON.stringify({requirementDraftId:'',fieldPath:'/statement',
    documentRevisionId:'',occurrenceId:'',start:0,end:0,role:'PRIMARY'},null,2)
  $('[data-ev-save]').onclick=()=>{if(evidenceRequest)evidenceAction(null,null,true)}
  let runView=null,runReadSeq=0,priorityPreview=null,prioritySeq=0
  let queueOffset=0,queueNext=null,queueRequest,queueTimer
  let queueLocation=null
  const queuePanel=$('[data-queue-panel]')
  async function queueRead(locate=false, focusLocation=false){
    if(!dialog.open||!queuePanel.open||!task)return
    queueRequest?.abort()
    const owner=queueRequest=new AbortController(),selected=task
    queueBusy=true
    queueLocation=null
    $('[data-task-prev]').disabled=$('[data-task-next]').disabled=true
    $('[data-task-position]').textContent=''
    const params=new URLSearchParams({snapshot:snapshot.snapshotId,task:selected,offset:String(queueOffset),limit:'50'})
    if(locate)params.set('locate','1')
    if($('[data-queue-state]').value)params.set('state',$('[data-queue-state]').value)
    try{
      const res=await request('/api/v1/run-queue?'+params,{signal:owner.signal,
        headers:{'X-SAEL-Session':snapshot.session||''}})
      const body=await res.json()
      if(!res.ok)throw Error(body.message||'実行キューを取得できません。')
      if(owner.signal.aborted||task!==selected)return
      const d=body.data, filter=$('[data-queue-state]'), current=filter.value
      if(locate&&Number.isInteger(d.offset))queueOffset=d.offset
      if(locate&&d.location){
        queueLocation={task:selected,...d.location}
        $('[data-task-position]').textContent=d.location.position+' / '+d.total
        $('[data-task-prev]').disabled=!d.location.previous
        $('[data-task-next]').disabled=!d.location.next
      }
      const states=[...new Set([...Object.keys(d.counts||{}),...(current?[current]:[])])].sort()
      filter.replaceChildren(new Option('すべて',''),...states.map(s=>new Option(s,s)));filter.value=current
      $('[data-queue-count]').textContent=d.initialized?
        Object.entries(d.counts||{}).map(([s,n])=>s+' '+n).join(' · ')+
        (d.metrics?' · Task義務割当 期待 '+d.metrics.expected+' / 確定 '+d.metrics.committed+
          ' / 残存 '+d.metrics.remaining+' / 人間承認 '+(d.metrics.approved??'未集計'):''):'台帳未作成'
      const rows=$('[data-queue-rows]'), focused=rows.contains(document.activeElement)?document.activeElement:null
      const focusKey=focused?.dataset.queueFocus
      const opened=new Set([...rows.querySelectorAll('details[open]')].map(n=>n.dataset.task))
      const scroll=rows.closest('.decision-scroll')?.scrollTop
      rows.replaceChildren()
      for(const item of d.items){
        const tr=document.createElement('tr'),button=document.createElement('button'),cell=document.createElement('td')
        button.type='button';button.textContent=item.task_id
        button.dataset.queueFocus=item.task_id
        button.setAttribute('aria-current',String(item.task_id===task))
        button.onclick=async()=>{task=item.task_id;await load();if(task===item.task_id)void queueRead(true,true)}
        cell.append(button);tr.append(cell)
        const stateCell=document.createElement('td');stateCell.append(statusBadge(document,item.state));tr.append(stateCell)
        for(const value of [item.priority,item.attempts]){
          const td=document.createElement('td');td.textContent=String(value);tr.append(td)
        }
        const reason=document.createElement('td');reason.textContent=item.reason||'—'
        if(item.leaseObservation&&item.leaseObservation!=='NOT_APPLICABLE'){
          const lease=document.createElement('p')
          const label={EXPIRED:'期限切れ',WITHIN_DEADLINE:'期限内（稼働確認とは別）',UNKNOWN:'期限不明'}
          lease.textContent='リース世代 '+item.lease_gen+' · '+(label[item.leaseObservation]||'不明')+
            (Number.isFinite(item.expires)?' · '+new Date(item.expires*1000).toLocaleString():'')
          reason.append(lease)
        }
        if(Number.isFinite(item.retry_not_before)){
          const retry=document.createElement('p')
          retry.textContent='再試行可能時刻 · '+new Date(item.retry_not_before*1000).toLocaleString()
          reason.append(retry)
        }
        if(item.blockerCount){
          const details=document.createElement('details'),summary=document.createElement('summary')
          details.dataset.task=item.task_id;details.open=opened.has(item.task_id)
          summary.dataset.queueFocus=item.task_id+':dependencies'
          summary.textContent='未完了の依存 '+item.blockerCount+' 件';details.append(summary)
          for(const dep of item.blockers){
            const b=document.createElement('button');b.type='button'
            b.dataset.queueFocus=item.task_id+':'+dep.taskId
            b.textContent=dep.taskId+' · '+(dep.state||'不明')
            b.onclick=()=>{task=dep.taskId;load()}
            details.append(b)
          }
          if(item.blockerCount>item.blockers.length){
            const more=document.createElement('p');more.textContent='残り '+(item.blockerCount-item.blockers.length)+' 件。タスク詳細で確認できます。'
            details.append(more)
          }
          reason.append(details)
        }
        tr.append(reason)
        rows.append(tr)
      }
      if(focusKey&&document.activeElement===document.body)
        [...rows.querySelectorAll('[data-queue-focus]')].find(n=>n.dataset.queueFocus===focusKey)?.focus({preventScroll:true})
      if(scroll!=null)rows.closest('.decision-scroll').scrollTop=scroll
      if(focusLocation){
        const active=[...rows.querySelectorAll('[data-queue-focus]')].find(n=>n.dataset.queueFocus===selected)
        active?.focus();active?.scrollIntoView({block:'nearest',inline:'nearest'})
      }
      queueNext=d.nextOffset
      $('[data-queue-page]').textContent=d.total?(queueOffset+1)+'–'+(queueOffset+d.items.length)+' / '+d.total:'0 / 0'
      $('[data-queue-prev]').disabled=!queueOffset;$('[data-queue-next]').disabled=queueNext==null
    }catch(e){if(!owner.signal.aborted)$('[data-queue-count]').textContent=e.message}
    finally{if(queueRequest===owner)queueBusy=false}
  }
  function queueFollow(){
    clearInterval(queueTimer)
    if(dialog.open&&queuePanel.open&&$('[data-queue-follow]').checked)
      queueTimer=setInterval(()=>{if(!queueBusy)void queueRead(!!queueLocation)},5000)
  }
  let queueBusy=false
  queuePanel.ontoggle=()=>{if(queuePanel.open)void queueRead();else queueRequest?.abort();queueFollow()}
  $('[data-queue-follow]').onchange=queueFollow
  $('[data-queue-refresh]').onclick=()=>void queueRead()
  $('[data-queue-locate]').onclick=()=>{
    $('[data-queue-state]').value='';queueOffset=0;void queueRead(true,true)
  }
  async function stepQueueTask(direction){
    const destination=queueLocation?.task===task?queueLocation[direction]:null
    if(!destination)return
    task=destination
    await load()
    if(task===destination&&queuePanel.open)await queueRead(true,true)
  }
  $('[data-task-prev]').onclick=()=>void stepQueueTask('previous')
  $('[data-task-next]').onclick=()=>void stepQueueTask('next')
  $('[data-queue-state]').onchange=()=>{queueOffset=0;void queueRead()}
  $('[data-queue-prev]').onclick=()=>{queueOffset=Math.max(0,queueOffset-50);void queueRead()}
  $('[data-queue-next]').onclick=()=>{if(queueNext!=null){queueOffset=queueNext;void queueRead()}}
  function resetPriority(){
    priorityPreview=null;prioritySeq++
    $('[data-priority-preview]').disabled=!runDigest||runView?.state!=='READY'
    $('[data-priority-apply]').disabled=true
    $('[data-priority-result]').textContent=''
  }
  $('[data-priority]').oninput=resetPriority
  async function runControlAction(operation,payload){
    const actor=$('[data-run-actor]').value.trim(),reason=$('[data-run-reason]').value.trim()
    if(!task||!runDigest||!actor||!reason)throw Error('状態取得、担当、理由が必要です')
    const res=await request('/api/v1/run-action',{method:'POST',headers:{'Content-Type':'application/json',
      'X-SAEL-Session':snapshot.session||'','X-SAEL-Confirm':'yes'},
      body:JSON.stringify({snapshot:snapshot.snapshotId,task,operation,actor,reason,shardDigest:runDigest,payload})})
    const body=await res.json()
    if(!res.ok)throw Error(body.message||'操作できません')
    return body.data
  }
  $('[data-priority-preview]').onclick=async()=>{
    resetPriority()
    const seq=prioritySeq,selected=task,priority=Number($('[data-priority]').value)
    try{
      if(!$('[data-priority]').value||!Number.isInteger(priority))throw Error('整数を入力してください')
      const result=await runControlAction('priority-preview',{priority})
      if(seq!==prioritySeq||selected!==task)return
      priorityPreview={priority,digest:result.digest,task:selected}
      $('[data-priority-result]').textContent='対象 '+result.total+' 件 · 選択行 '+result.oldPosition+' → '+result.newPosition+
        '\n変更前 '+JSON.stringify(result.before)+'\n変更後 '+JSON.stringify(result.after)
      $('[data-priority-apply]').disabled=false
    }catch(e){if(seq===prioritySeq)$('[data-priority-result]').textContent=e.message}
  }
  $('[data-priority-apply]').onclick=async()=>{
    const preview=priorityPreview
    if(!preview||preview.task!==task||!window.confirm('待機タスクの優先度を保存しますか？'))return
    resetPriority()
    try{
      await runControlAction('priority-apply',{priority:preview.priority,digest:preview.digest})
      await runRead()
    }catch(e){$('[data-priority-result]').textContent=e.message}
  }
  $('[data-plan-control]').onclick=async()=>{
    const state=runView?.planState
    if(!['ACTIVE','PAUSED'].includes(state))return
    const op=state==='ACTIVE'?'plan-pause':'plan-resume'
    const message=state==='ACTIVE'?'この台帳の shard 内で新規取得を停止しますか？ 実行中の処理は継続します。':
      'この台帳の shard 内で新規取得を再開しますか？'
    if(!window.confirm(message))return
    try{await runControlAction(op,null);await runRead()}
    catch(e){$('[data-plan-state]').textContent=e.message}
  }
  let cancelPage=null,cancelSeq=0
  function resetCancelImpact(){
    cancelSeq++;cancelPage=null
    $('[data-cancel-count]').textContent='';$('[data-cancel-rows]').textContent=''
    $('[data-cancel-prev]').disabled=$('[data-cancel-next]').disabled=true
  }
  function runImpact(){
    const op=$('[data-run-op]').value, d=runView
    resetCancelImpact();$('[data-cancel-impact]').hidden=op!=='cancel'
    const labels={initialize:'shard の実行台帳を作成します',claim:'選択タスクの未処理義務を worker に割り当てます',
      pause:'選択タスクの停止を要求します',resume:'選択タスクを再開待ちに戻します',
      cancel:'選択タスクの結果受付を停止します。実行中の外部処理は別途停止確認が必要です',
      'confirm-cancel':'対象 Attempt の外部処理が停止したことを確認し、取消を確定します',
      recover:'期限切れ lease を検査します','preview-output':'出力を検査します。結果の確定は行いません',
      'preview-contract':'構造化出力を検査します。結果の確定は行いません'}
    $('[data-run-impact]').textContent=(labels[op]||'選択タスクに操作を適用します')+
      (d?.detailPages?' · 残存義務 '+d.detailPages.remaining.total+' 件':'')
  }
  $('[data-run-op]').onchange=runImpact
  async function readCancelImpact(offset=0){
    const seq=++cancelSeq,selected=task,digest=runDigest
    cancelPage=null
    $('[data-cancel-count]').textContent='取得中…'
    $('[data-cancel-prev]').disabled=$('[data-cancel-next]').disabled=true
    try{
      const page=await runControlAction('cancel-preview',{offset})
      if(seq!==cancelSeq||selected!==task||digest!==runDigest)return
      if(offset&&cancelPage?.impactDigest!==page.impactDigest){
        resetCancelImpact()
        $('[data-cancel-count]').textContent='依存影響が変わりました。先頭から再取得してください。'
        return
      }
      cancelPage={...page,task:selected,digest}
      $('[data-cancel-count]').textContent='依存 '+page.total+' 件 · '+(page.total?offset+1:0)+'–'+(offset+page.dependents.length)
      $('[data-cancel-rows]').textContent=page.dependents.map(d=>d.task_id+' · '+d.state).join('\n')
      $('[data-cancel-prev]').disabled=offset===0
      $('[data-cancel-next]').disabled=page.nextOffset==null
    }catch(e){if(seq===cancelSeq)$('[data-cancel-count]').textContent=e.message}
  }
  $('[data-cancel-preview]').onclick=()=>readCancelImpact()
  $('[data-cancel-prev]').onclick=()=>readCancelImpact(Math.max(0,(cancelPage?.offset||0)-100))
  $('[data-cancel-next]').onclick=()=>{if(cancelPage?.nextOffset!=null)readCancelImpact(cancelPage.nextOffset)}
  let detailRequest=null,detailOffset=0,detailNext=null,eventTimer=null
  const eventCursors=new Map()
  function eventFollow(){
    clearInterval(eventTimer)
    if(dialog.open&&$('[data-run-details]').open&&$('[data-run-section]').value==='events'&&$('[data-event-follow]').checked)
      eventTimer=setInterval(()=>{
        if(!dialog.open||!$('[data-run-details]').open||detailOffset!==0||$('[data-run-detail]').scrollTop>0){
          $('[data-event-follow]').checked=false;clearInterval(eventTimer);return
        }
        if(!detailRequest)void readRunDetails()
      },5000)
  }
  function resetRunDetails(){
    detailRequest?.abort();detailOffset=0;detailNext=null
    $('[data-run-detail]').textContent='';$('[data-run-detail-count]').textContent=''
    $('[data-run-prev]').disabled=true;$('[data-run-next]').disabled=true
  }
  async function readRunDetails(offset=0){
    resetRunDetails()
    if(!task)return
    const selected=task,section=$('[data-run-section]').value
    const controller=detailRequest=new AbortController()
    const query=new URLSearchParams({snapshot:snapshot.snapshotId,task:selected,section,
      offset:String(offset),limit:'100'})
    if(section==='events'){
      if(offset===0)eventCursors.clear()
      if(offset!==0&&!eventCursors.has(offset)){detailRequest=null;return}
      query.set('cursor','1');query.set('offset','0')
      if(offset!==0)query.set('before',String(eventCursors.get(offset)))
    }
    try{
      const res=await request('/api/v1/run-workbench?'+query,{signal:controller.signal,
        headers:{'X-SAEL-Session':snapshot.session||''}})
      const body=await res.json()
      if(controller.signal.aborted||task!==selected)return
      if(!res.ok)throw Error(body.message||'一覧を取得できません')
      const d=body.data
      if(section==='events'){
        detailOffset=offset;detailNext=d.nextBefore==null?null:offset+100
        if(detailNext!=null)eventCursors.set(detailNext,d.nextBefore)
      }else{detailOffset=d.offset;detailNext=d.nextOffset}
      $('[data-run-detail]').textContent=JSON.stringify(d.items,null,2)
      $('[data-run-detail-count]').textContent=section==='events'?' '+(Math.floor(offset/100)+1)+' ページ · '+d.items.length+' 件':
        ' '+d.total+' 件 · '+(d.total?d.offset+1:0)+'–'+(d.offset+d.items.length)
      $('[data-run-prev]').disabled=detailOffset===0;$('[data-run-next]').disabled=detailNext==null
    }catch(e){if(!controller.signal.aborted)$('[data-run-detail]').textContent=e.message}
    finally{if(detailRequest===controller)detailRequest=null}
  }
  $('[data-run-section]').onchange=()=>{$('[data-event-follow]').checked=false;eventFollow();readRunDetails()}
  $('[data-event-follow]').onchange=()=>{
    if($('[data-run-section]').value!=='events'){$('[data-event-follow]').checked=false;return}
    if($('[data-event-follow]').checked){$('[data-run-detail]').scrollTop=0;readRunDetails()}
    eventFollow()
  }
  $('[data-run-details]').ontoggle=()=>{eventFollow();if($('[data-run-details]').open&&runView?.initialized)readRunDetails()}
  function stopEventFollow(){
    $('[data-event-follow]').checked=false;clearInterval(eventTimer)
  }
  $('[data-run-detail]').style.cssText='max-height:20rem;overflow:auto;white-space:pre-wrap;overflow-wrap:anywhere'
  $('[data-run-detail]').onscroll=()=>{if($('[data-run-detail]').scrollTop>0)stopEventFollow()}
  $('[data-run-prev]').onclick=()=>{stopEventFollow();readRunDetails(Math.max(0,detailOffset-100))}
  $('[data-run-next]').onclick=()=>{stopEventFollow();if(detailNext!=null)readRunDetails(detailNext)}
  async function runRead(pkg=false){
    if(!task)return
    resetRunDetails()
    const selected=task,seq=++runReadSeq
    runDigest=null;runView=null
    resetPriority()
    $('[data-plan-control]').disabled=true
    $('[data-plan-state]').textContent=''
    $('[data-run-apply]').disabled=true
    $('[data-run-ledger]').replaceChildren()
    $('[data-run-diagnostics]').replaceChildren()
    $('[data-run-summary]').textContent='選択タスクの台帳を取得中…'
    try{
      const q=new URLSearchParams({snapshot:snapshot.snapshotId,task:selected,...(pkg?{package:'1'}:{})})
      const res=await request('/api/v1/run-workbench?'+q,{headers:{'X-SAEL-Session':snapshot.session||''}})
      const body=await res.json()
      if(!res.ok)throw Error(body.message||'台帳を取得できません')
      if(task!==selected||seq!==runReadSeq)return
      const d=body.data
      runView=d
      if(d.initialized&&$('[data-run-details]').open)readRunDetails()
      if(queuePanel.open)void queueRead()
      runDigest=d.shardDigest
      $('[data-plan-state]').textContent='台帳計画（shard） '+(d.planState||'不明')
      $('[data-plan-control]').disabled=!['ACTIVE','PAUSED'].includes(d.planState)
      $('[data-plan-control]').textContent=d.planState==='PAUSED'?'計画の新規取得を再開':'計画の新規取得を停止'
      $('[data-priority]').value=String(d.priority??0)
      resetPriority()
      const summary=$('[data-run-summary]');summary.replaceChildren()
      renderRunLedger($('[data-run-ledger]'),d,selected,{onSelectAction:op=>{
        $('[data-run-op]').value=op
        runImpact()
        $('[data-run-actor]').focus()
      }})
      for(const value of [d.initialized?'状態 '+d.state:'台帳未作成',
        '確定 '+(d.detailPages?.committed.total??0)+' · 残存 '+(d.detailPages?.remaining.total??'—'),
        'checkpoint '+(d.checkpoints?.length??0),
        '競合 '+(d.detailPages?.conflicts.total??d.conflicts?.length??0),
        Object.entries(d.shardStates||{}).map(([s,n])=>s+' '+n).join(' / ')]){
        if(!value)continue
        const row=document.createElement('p');row.textContent=value;summary.append(row)
      }
      if(d.completionPreview){
        const c=d.completionPreview, panel=document.createElement('details')
        const heading=document.createElement('summary')
        heading.textContent='計画終了判定 · 未処理 '+c.remaining+' · 未解決タスク '+c.unresolvedTasks
        const note=document.createElement('p')
        note.textContent='期待 '+c.expected+' / 処理済み '+c.processed+' · 人間承認は未確認のため終了不可'
        const load=document.createElement('button'), rows=document.createElement('pre')
        load.textContent='未処理の次ページを表示'
        let offset=0
        const closePreview=document.createElement('button'), close=document.createElement('button')
        closePreview.textContent='終了操作を確認';close.textContent='計画を終了';close.disabled=true
        let closureToken=null
        closePreview.onclick=async()=>{
          closureToken=null;close.disabled=true
          try{
            const result=await runControlAction('plan-close-preview',null)
            if(task!==selected)return
            closureToken=result.eligible?result.previewDigest:null;close.disabled=!closureToken
            note.textContent=result.eligible?'終了条件を満たしています':'終了条件を満たしていません'
          }catch(error){note.textContent=error.message}
        }
        close.onclick=async()=>{
          if(!closureToken||!window.confirm('承認済みの計画を終了しますか？'))return
          close.disabled=true
          try{await runControlAction('plan-close',{preview:closureToken});if(task===selected)await runRead()}
          catch(error){note.textContent=error.message}
        }
        load.onclick=async()=>{
          load.disabled=true
          try{
            const page=await runControlAction('plan-completion-preview',{offset,limit:50})
            if(task!==selected)return
            note.textContent='期待 '+page.expected+' / 処理済み '+page.processed+
              ' / 人間承認 '+(page.approved??'未確認')+' · '+(page.canClose?'終了可能':'終了不可')
            rows.textContent=JSON.stringify(page.missing,null,2)
            offset=page.nextOffset??0
            load.textContent=page.nextOffset==null?'先頭ページを表示':'未処理の次ページを表示'
          }catch(error){rows.textContent=error.message}
          finally{load.disabled=false}
        }
        panel.append(heading,note,load,closePreview,close,rows);summary.append(panel)
      }
      if(d.initialized){
        const panel=document.createElement('details'), heading=document.createElement('summary')
        heading.textContent='AI結果の人間レビュー'
        const key=document.createElement('input'), decision=document.createElement('select')
        key.placeholder='結果のキー';key.setAttribute('aria-label','結果のキー')
        for(const value of ['APPROVE','REJECT','REQUEST_REANALYSIS','REQUEST_EVIDENCE','REOPEN']){
          const option=document.createElement('option');option.value=value;option.textContent=value;decision.append(option)
        }
        decision.setAttribute('aria-label','レビュー判断')
        const inspect=document.createElement('button'), preview=document.createElement('button')
        const commit=document.createElement('button'), output=document.createElement('pre')
        inspect.textContent='根拠と版を取得';preview.textContent='判断をプレビュー';commit.textContent='判断を記録'
        preview.disabled=commit.disabled=true
        let current=null, pending=null
        function reset(){current=pending=null;preview.disabled=commit.disabled=true}
        key.oninput=reset
        decision.onchange=()=>{pending=null;commit.disabled=true}
        inspect.onclick=async()=>{
          reset()
          try{
            const result=await runControlAction('result-review-inspect',{key:key.value.trim()})
            if(task!==selected)return
            current={key:key.value.trim(),version:result.version};output.textContent=JSON.stringify(result,null,2)
            preview.disabled=!result.authorKnown
          }catch(error){output.textContent=error.message}
        }
        preview.onclick=async()=>{
          if(!current)return
          pending=null;commit.disabled=true
          try{
            const request={...current,decision:decision.value,requestKey:crypto.randomUUID()}
            const result=await runControlAction('result-review-preview',request)
            if(task!==selected)return
            pending={...request,preview:result.previewDigest};output.textContent=JSON.stringify(result,null,2)
            commit.disabled=false
          }catch(error){output.textContent=error.message}
        }
        commit.onclick=async()=>{
          if(!pending||!window.confirm('この人間レビュー判断を記録しますか？'))return
          commit.disabled=true
          try{
            const result=await runControlAction('result-review-commit',pending)
            output.textContent=JSON.stringify(result,null,2);reset()
          }catch(error){output.textContent=error.message}
        }
        panel.append(heading,key,decision,inspect,preview,commit,output);summary.append(panel)
      }
      if(d.subscriptionHistory===null){
        const warning=document.createElement('p');warning.textContent='外部 AI の実行履歴を取得できません。'
        summary.append(warning)
      }else if(d.subscriptionHistory?.length){
        const history=document.createElement('details'),title=document.createElement('summary')
        title.textContent='外部 AI の実行履歴 · '+d.subscriptionHistory.length+' 件（最大20件）'
        history.append(title)
        for(const attempt of d.subscriptionHistory){
          const line=document.createElement('p')
          line.textContent=attempt.attempt+' · 世代 '+attempt.generation+' · '+attempt.state
          if(attempt.state==='pending_validation'){
            const preview=document.createElement('button');preview.textContent='保存結果を検証'
            const submit=document.createElement('button');submit.textContent='検証結果を台帳に登録';submit.disabled=true
            const result=document.createElement('pre');result.setAttribute('role','status')
            preview.onclick=async()=>{
              preview.disabled=true;submit.disabled=true;result.textContent='検証中…'
              try{
                const data=await runControlAction('subscription-preview',{attempt:attempt.attempt})
                if(task===selected){
                  result.textContent=JSON.stringify(data,null,2)
                  submit.disabled=data.headerValid!==true||!!data.registration&&!data.recovered
                }
              }catch(error){result.textContent=error.message}
              finally{preview.disabled=false}
            }
            submit.onclick=async()=>{
              if(!window.confirm('検証済みの保存結果を台帳に登録しますか？ 人間の承認は別途必要です。'))return
              submit.disabled=preview.disabled=true
              try{
                const data=await runControlAction('subscription-submit',{attempt:attempt.attempt})
                if(task===selected){result.textContent=JSON.stringify(data,null,2);await runRead()}
              }catch(error){result.textContent=error.message;preview.disabled=false}
            }
            line.append(' ',preview,submit,result)
          }
          history.append(line)
        }
        for(const hold of d.subscriptionHolds||[]){
          const row=document.createElement('p'),button=document.createElement('button')
          row.textContent='提供元 '+hold.providerId+' · '+hold.reason+' · 解除時刻未確認 '
          button.textContent='提供元の停止を解除'
          button.onclick=async()=>{
            if(!window.confirm('提供元の利用制限が解除されたことを確認しましたか？'))return
            button.disabled=true
            try{
              await runControlAction('subscription-release',{token:hold.token})
              if(task===selected)await runRead()
            }catch(error){row.append(document.createTextNode(' · '+error.message));button.disabled=false}
          }
          row.append(button);history.append(row)
        }
        summary.append(history)
      }
      runImpact()
      $('[data-run-state]').textContent=JSON.stringify(d,null,2)
      $('[data-run-apply]').disabled=!runDigest
      if(pkg&&d.attempt)$('[data-run-payload]').value=JSON.stringify(
        $('[data-run-op]').value.includes('contract')?
          {attempt:d.attempt,generation:d.generation,raw:JSON.stringify(d.contractHeader)+'\n'}:
        $('[data-run-op]').value.includes('output')?
          {attempt:d.attempt,generation:d.generation,raw:'',finish:null,usage:null}:
          {attempt:d.attempt,generation:d.generation,inputDigest:d.inputDigest,results:{}},null,2)
    }catch(e){if(seq===runReadSeq&&task===selected)$('[data-run-state]').textContent=e.message}
  }
  $('[data-run-load]').onclick=()=>runRead()
  $('[data-run-package]').onclick=()=>runRead(true)
  let runApplying=false
  $('[data-run-apply]').onclick=async()=>{
    if(runApplying)return
    const selectedTask=task,selectedDigest=runDigest,apply=$('[data-run-apply]')
    runApplying=true;apply.disabled=true
    try{
      const actor=$('[data-run-actor]').value.trim(),reason=$('[data-run-reason]').value.trim()
      if(!task||!runDigest||!actor||!reason)throw Error('状態取得、担当、理由が必要です')
      const operation=$('[data-run-op]').value
      const payload=operation==='confirm-cancel'?{attempt:runView?.attempt,generation:runView?.generation,stopped:true}:
        operation==='cancel'?{state:runView?.state,generation:runView?.generation,impactDigest:cancelPage?.impactDigest}:
        (operation.includes('output')||operation.includes('contract')||['exchange-preview','exchange-submit'].includes(operation))?
          JSON.parse($('[data-run-payload]').value):null
      let prompt=operation==='confirm-cancel'?'対象 Attempt '+payload.attempt+' の外部処理が停止したことを確認済みですか？':
        '選択タスクに操作 '+operation+' を実行しますか？'
      if(operation==='cancel'){
        if(!cancelPage||cancelPage.task!==selectedTask||cancelPage.digest!==selectedDigest){
          $('[data-cancel-impact]').open=true
          await readCancelImpact()
          $('[data-run-feedback]').textContent='依存影響を確認してから取消を実行してください。'
          return
        }
        const impact=await runControlAction('cancel-preview',{offset:0})
        if(task!==selectedTask||runDigest!==selectedDigest)throw Error('対象が変わりました。状態を再取得してください。')
        if(!payload.impactDigest||impact.impactDigest!==payload.impactDigest){
          resetCancelImpact()
          throw Error('依存影響が変わりました。影響を再取得してください。')
        }
        prompt='選択タスクを取り消しますか？ 依存先への波及 '+impact.total+' 件。未完了の前提を持つタスクは取得できません。'
      }
      if(!window.confirm(prompt))return
      if(task!==selectedTask||runDigest!==selectedDigest)throw Error('対象が変わりました。状態を再取得してください。')
      const res=await request('/api/v1/run-action',{method:'POST',headers:{'Content-Type':'application/json',
        'X-SAEL-Session':snapshot.session||'','X-SAEL-Confirm':'yes'},
        body:JSON.stringify({snapshot:snapshot.snapshotId,task:selectedTask,operation,actor,reason,shardDigest:selectedDigest,payload})})
      const body=await res.json()
      if(!res.ok)throw Error(body.message||'操作できません')
      if(task!==selectedTask||runDigest!==selectedDigest)return
      $('[data-run-diagnostics]').replaceChildren()
      $('[data-run-state]').textContent=JSON.stringify(body.data,null,2)
      if(operation==='exchange-export'){
        const d=body.data
        $('[data-run-summary]').textContent='交換用フォルダー '+d.bundle.directory+' · 結果の保存先 '+d.bundle.result
        $('[data-run-payload]').value=JSON.stringify({packageDigest:d.packageDigest},null,2)
        $('[data-run-op]').value='exchange-preview'
      }else if(operation==='preview-contract'||operation==='exchange-preview'){
        const d=body.data
        $('[data-run-summary]').textContent='ヘッダ '+(d.headerValid?'有効':'無効')+
          ' · stream 完了 '+String(d.streamComplete)+' · 受理候補 '+(d.counts?.accepted??d.partialObligations?.length??0)+
          ' · 未返却 '+(d.missing?.length??0)+' · 隔離 '+(d.quarantined?.length??0)+
          ' · 意味レビュー '+d.semanticReview
      }else if(operation==='preview-output'){
        const d=body.data
        renderOutputDiagnostics($('[data-run-diagnostics]'),d,payload?.raw||'')
        $('[data-run-summary]').textContent='終了 '+d.termination+' · 期待 '+d.expectedCount+
          ' · 受理候補 '+d.acceptedCount+' · 残存 '+(d.remaining?.length??'未確定')+
          ' · 要レビュー '+(d.review?.length??'未確定')+' · 構造完了 '+String(d.structuralComplete)
      }else $('[data-run-summary]').textContent='操作結果を保存しました。状態を再取得してください。'
      runView=null;runReadSeq++;$('[data-run-ledger]').replaceChildren();runImpact()
      runDigest=null;$('[data-run-apply]').disabled=true
      if(['initialize','claim','pause','resume','cancel','confirm-cancel','recover','submit-contract',
        'exchange-export','exchange-preview','exchange-submit'].includes(operation)){
        $('[data-run-feedback]').textContent='操作を記録しました。台帳を更新しています。'
        await runRead()
        if(task===selectedTask)$('[data-run-feedback]').textContent=operation==='exchange-export'?
          '結果の保存先 '+body.data.bundle.result:
          operation==='exchange-preview'?'交換結果を検査しました。登録する場合は交換結果を検査・登録を選択してください。':
          runDigest?'操作を記録し、台帳を更新しました。':'操作を記録しました。台帳を再取得してください。'
      }
    }catch(e){if(task===selectedTask)$('[data-run-state]').textContent=e.message}
    finally{runApplying=false;apply.disabled=!runDigest}
  }
  async function load(){
    invalidateGraphReads()
    $('[data-run-feedback]').textContent=''
    for(const n of ['source','compare','result'])$('[data-gap-'+n+']').textContent=''
    runDigest=null;runView=null;runReadSeq++;$('[data-run-ledger]').replaceChildren();$('[data-run-apply]').disabled=true
    $('[data-run-summary]').replaceChildren();runImpact()
    evidenceRequest=null;$('[data-ev-save]').disabled=true
    negativeRequest=null;$('[data-neg-save]').disabled=true
    passDigest=null;$('[data-pass-prepare]').disabled=true
    cmpRequest=null;cmpOffset=0;cmpTotal=0;$('[data-cmp-save]').disabled=true
    $('[data-cmp-review-save]').disabled=true;$('[data-cmp-rows]').replaceChildren()
    for(const n of ['left','right','formal','result'])$('[data-cmp-'+n+']').textContent=''
    passOffset=0;passTotal=0;$('[data-pass-rows]').replaceChildren()
    for(const name of ['pass-result','run-state','ev-result','ev-quote','neg-result']){
      $('[data-'+name+']').textContent=''
    }
    active?.abort();const controller=active=new AbortController()
    const params=new URLSearchParams({snapshot:snapshot.snapshotId,offset:String(offset),limit:'50'})
    if(task)params.set('task',task)
    if($('[data-status-filter]').value)params.set('status',$('[data-status-filter]').value)
    $('[data-status]').textContent='取得中…'
    $('[data-prev]').disabled=!offset;$('[data-next]').disabled=true
    try{
      const res=await request('/api/v1/planner-workbench?'+params,{signal:controller.signal,
        headers:{'X-SAEL-Session':snapshot.session||''}})
      const body=await res.json()
      if(controller.signal.aborted)return
      if(!res.ok)throw Error(body.message||'計画を取得できません')
      const data=body.data
      if(!data.available){$('[data-status]').textContent='計画データベースが未登録です。';return}
      const m=data.meta
      const counts=new Map()
      for(const item of data.items)counts.set(item.status,(counts.get(item.status)||0)+1)
      $('[data-page-states]').textContent='表示ページの計画状態 · '+
        [...counts].map(([state,n])=>state+' '+n).join(' / ')+' · 実行状態は台帳で確認'
      $('[data-status]').textContent=m.planId+' · 期待義務 '+m.expected+' · shard '+data.storedShards+'/'+m.shardCount+
        ' · タスク '+data.stats.tasks+' · blocked '+data.stats.blocked+
        ' · 推定入力 '+(data.stats.primaryTokens+data.stats.supplementaryTokens)+' · 出力 '+data.stats.outputTokens+
        (data.stale?' · 旧版':m.provisional?' · 暫定':'')
      const tableBody=$('tbody'), activeElement=document.activeElement
      const focusedRow=tableBody.contains(activeElement)?activeElement.closest('[data-task-id]'):null
      const focusId=focusedRow?.dataset.taskId, focusChoice=activeElement?.type==='checkbox'
      tableBody.replaceChildren()
      for(const item of data.items){
        const tr=document.createElement('tr')
        tr.dataset.taskId=item.id
        const choice=document.createElement('input');choice.type='checkbox';choice.checked=selection.has(item.id)
        choice.disabled=item.status==='SUPERSEDED';choice.setAttribute('aria-label',item.id+' を選択')
        choice.onclick=e=>e.stopPropagation()
        choice.onchange=()=>{
          if(choice.checked)selection.set(item.id,item.shard);else selection.delete(item.id)
          previewDigest=null;$('[data-save]').disabled=true
          task=item.id;load()
        }
        const cell=document.createElement('td');cell.append(choice,item.id);tr.append(cell)
        const state=document.createElement('td');state.textContent=item.status;tr.append(state)
        tr.tabIndex=0;tr.setAttribute('aria-current',String(task===item.id))
        const choose=()=>{task=item.id;load()}
        tr.onclick=choose;tr.onkeydown=e=>{
          if(e.target!==tr||e.isComposing||e.ctrlKey||e.metaKey||e.altKey)return
          if(e.key==='Enter'){e.preventDefault();choose();return}
          if(e.key==='ArrowUp'||e.key==='ArrowDown'){
            const target=e.key==='ArrowUp'?tr.previousElementSibling:tr.nextElementSibling
            if(target){e.preventDefault();target.focus()}
          }
        };tableBody.append(tr)
      }
      // Preserve table focus only if it remained there while the request ran.
      if(focusId){
        const row=[...tableBody.children].find(el=>el.dataset.taskId===focusId)
        const target=focusChoice?row?.querySelector('input'):row
        if(target&&!target.disabled)target.focus({preventScroll:true})
      }
      next=data.nextOffset
      $('[data-page]').textContent=data.total?(offset+1)+'–'+Math.min(offset+50,data.total):'0 件'
      $('[data-next]').disabled=next==null
      const primary=$('[data-primary]'), context=$('[data-context]'), preview=$('[data-source-preview]')
      primary.replaceChildren();context.replaceChildren();preview.textContent=''
      if(data.detail){
        const showSource=(id,role,refs)=>{
          const source=data.detail.sources[id]
          preview.textContent=[role+' · '+id,JSON.stringify(source?.locator||{},null,2),
            source?.text??'原文を取得できません。',source?.textTruncated?'原文表示は途中までです。':'',
            ...refs].filter(Boolean).join('\n')
        }
        const groups=new Map()
        for(const o of data.detail.obligations){
          if(!groups.has(o.sourceRef))groups.set(o.sourceRef,[])
          groups.get(o.sourceRef).push(o.reference?.question||o.perspectiveId)
        }
        for(const [id,refs] of groups){
          const b=document.createElement('button');b.textContent='PRIMARY · '+id+' · '+refs.length+' 義務'
          b.onclick=()=>showSource(id,'PRIMARY',refs);primary.append(b)
        }
        for(const s of data.detail.supplementary){
          const b=document.createElement('button');b.textContent='SUPPLEMENTARY · '+s.occurrenceId+' · '+s.reason
          b.onclick=()=>showSource(s.occurrenceId,'SUPPLEMENTARY',[s.reason]);context.append(b)
        }
        if(groups.size){const [id,refs]=groups.entries().next().value;showSource(id,'PRIMARY',refs)}
      }
      $('[data-budget]').textContent=data.detail?JSON.stringify({budget:data.detail.task.budget,
        manifest:data.detail.task.budgetManifest,
        dependencies:data.detail.task.dependencies,diagnostics:data.detail.task.diagnostics,
        blockReason:data.detail.task.blockReason},null,2):JSON.stringify(m.diagnostics,null,2)
      shardDigest=data.detail?.shardDigest||null
      if(data.detail?.budgetConfig){
        const c=data.detail.budgetConfig
        $('[data-budget-options]').value=JSON.stringify({profile:c.profile,limits:c.limits,reserves:c.reserves,
          correction:c.correction,policy_revision:c.policyRevision},null,2)
      }
      $('[data-budget-preview]').disabled=!task||data.stale
      // Selecting a task opens its current ledger without a second retrieval action.
      if(task&&data.detail)void runRead()
    }catch(e){if(!controller.signal.aborted)$('[data-status]').textContent=e.message}
  }
  $('[data-status-filter]').onchange=()=>{offset=0;task=null;selection.clear();previewDigest=null;$('[data-save]').disabled=true;load()}
  $('[data-prev]').onclick=()=>{offset=Math.max(0,offset-50);task=null;load()}
  $('[data-next]').onclick=()=>{if(next!=null){offset=next;task=null;load()}}
  for(const s of ['[data-operation]','[data-reason-code]','[data-actor]','[data-reason]'])
    $(s).oninput=()=>{previewDigest=null;$('[data-save]').disabled=true}
  async function revise(commit){
    const actor=$('[data-actor]').value.trim(),reason=$('[data-reason]').value.trim()
    if(!actor||!reason||!shardDigest||!selection.size||new Set(selection.values()).size!==1){
      $('[data-diff]').textContent='同一 shard のタスク、担当、理由を指定してください。';return
    }
    if(commit&&!previewDigest)return
    try{
      const res=await request('/api/v1/planner-revise',{method:'POST',headers:{'Content-Type':'application/json',
        'X-SAEL-Session':snapshot.session||'','X-SAEL-Confirm':'yes'},
        body:JSON.stringify({snapshot:snapshot.snapshotId,tasks:[...selection.keys()],
          operation:$('[data-operation]').value,splitReason:$('[data-reason-code]').value,actor,reason,
          shardDigest,previewDigest:commit?previewDigest:null,commit})})
      const body=await res.json()
      if(!res.ok)throw Error(body.message||'変更できません')
      if(commit){selection.clear();task=null;previewDigest=null;$('[data-save]').disabled=true;load();return}
      previewDigest=body.data.previewDigest;$('[data-diff]').textContent=JSON.stringify(body.data.diff,null,2)
      $('[data-save]').disabled=false
    }catch(e){$('[data-diff]').textContent=e.message}
  }
  $('[data-preview]').onclick=()=>revise(false)
  $('[data-save]').onclick=()=>revise(true)
  $('[data-budget-preview]').onclick=async()=>{
    const summary=$('[data-budget-summary]');summary.replaceChildren();summary.textContent='試算中…'
    try{
      const options=JSON.parse($('[data-budget-options]').value)
      const res=await request('/api/v1/budget-preview',{method:'POST',headers:{'Content-Type':'application/json',
        'X-SAEL-Session':snapshot.session||'','X-SAEL-Confirm':'yes'},
        body:JSON.stringify({snapshot:snapshot.snapshotId,task,options})})
      const body=await res.json()
      if(!res.ok)throw Error(body.message||'試算できません')
      const d=body.data, table=document.createElement('table')
      for(const [label,a,b] of [['タスク',d.before.taskCount,d.after.taskCount],
        ['blocked',d.before.blockedCount,d.after.blockedCount],
        ['主原文 token',d.before.primaryTokensEstimate,d.after.primaryTokensEstimate],
        ['補助文脈 token',d.before.supplementaryTokensEstimate,d.after.supplementaryTokensEstimate],
        ['出力予約 token',d.before.outputTokensReserve,d.after.outputTokensReserve]]){
        const row=document.createElement('tr')
        for(const v of [label,a??'未確定',b??'未確定']){
          const cell=document.createElement('td');cell.textContent=String(v);row.append(cell)
        }
        table.append(row)
      }
      summary.replaceChildren(table,document.createTextNode('変更割当 '+d.changedAssignments+
        ' · 品質評価 '+d.qualityEvaluation+' · '+d.note))
      $('[data-budget-diff]').textContent=JSON.stringify(d,null,2)
    }catch(e){summary.textContent=e.message;$('[data-budget-diff]').textContent=''}
  }
  $('[data-close]').onclick=()=>dialog.close()
  dialog.onclose=()=>{invalidateGraphReads();active?.abort();queueRequest?.abort();detailRequest?.abort();clearInterval(queueTimer);clearInterval(eventTimer)}
  button.onclick=()=>{offset=0;task=null;selection.clear();previewDigest=null;$('[data-save]').disabled=true;dialog.showModal();queueFollow();load()}
}
