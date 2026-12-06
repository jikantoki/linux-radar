// どのページでも使う部品：製作者情報ダイアログ
(function () {
  const MAKER_HTML = `
<dialog id="maker-dialog" class="dialog" aria-labelledby="maker-title">
  <form method="dialog" class="dialog-body">
    <div class="maker-head">
      <img src="assets/icon.png" alt="" width="64" height="64">
      <div>
        <h2 id="maker-title">製作者情報</h2>
        <p class="muted">このページとアプリ「レー探」の製作者</p>
      </div>
    </div>
    <dl class="maker-list">
      <dt>製作</dt>
      <dd><b>エノキ電気</b>　ENOKI ELECTRONICS</dd>
      <dt>Web サイト</dt>
      <dd><a href="https://enoki.xyz" target="_blank" rel="noopener">https://enoki.xyz</a></dd>
      <dt>GitHub</dt>
      <dd><a href="https://github.com/jikantoki/linux-radar" target="_blank" rel="noopener">jikantoki/linux-radar</a></dd>
      <dt>アプリ</dt>
      <dd>レー探（Linux Radar）— Motivnavi OS 用のオービス・取締り警報アプリ</dd>
      <dt>データ</dt>
      <dd>オービスの位置の一部と地図：© <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap contributors</a>（ODbL）<br>
        そのほかの取締りスポット：エノキ電気が独自に調べたもの</dd>
    </dl>
    <div class="dialog-actions">
      <button class="btn primary" value="close" autofocus>閉じる</button>
    </div>
  </form>
</dialog>`;

  function setup() {
    document.body.insertAdjacentHTML("beforeend", MAKER_HTML);
    const dlg = document.getElementById("maker-dialog");
    document.querySelectorAll("[data-open-maker]").forEach((b) =>
      b.addEventListener("click", (e) => { e.preventDefault(); dlg.showModal(); }));
    // 外側をタップしても閉じる
    dlg.addEventListener("click", (e) => { if (e.target === dlg) dlg.close(); });
    if (location.hash === "#maker") dlg.showModal();
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", setup);
  else setup();
})();
