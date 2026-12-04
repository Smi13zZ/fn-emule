/* fn-emule - HTTP layer towards the panel backend (CONTRACT.md 3)
 *
 * Every request uses a RELATIVE url on purpose: opened from the fnOS desktop
 * the page lives under /cgi/ThirdParty/fn-emule/index.cgi/, so an absolute
 * "/api/..." would escape the app's CGI mount point. No host or port is ever
 * hard-coded here.
 */
(function () {
  "use strict";

  const BASE = "./api";

  function qs(params) {
    if (!params) return "";
    const p = new URLSearchParams();
    Object.keys(params).forEach(function (k) {
      const v = params[k];
      if (v === undefined || v === null || v === "") return;
      p.append(k, v);
    });
    const s = p.toString();
    return s ? "?" + s : "";
  }

  async function request(path, opts) {
    opts = opts || {};
    const init = {
      method: opts.method || "GET",
      headers: Object.assign({}, opts.headers || {}),
      cache: "no-store",
      credentials: "same-origin",
    };
    /* 超时：升级收尾的探测必须设。面板停服那段时间，TCP 连接可能既不返回
       也不立刻 RST，fetch 会一直挂着；reloadWhenBack 靠 catch 推进退避重试，
       挂住就等于永远不重试，遮罩停在「已更新到 vX」不再动，看着就是卡死。 */
    const timeoutMs = Number(opts.timeout) || 0;
    if (timeoutMs > 0 && typeof AbortController === "function") {
      const ctrl = new AbortController();
      init.signal = ctrl.signal;
      setTimeout(function () { try { ctrl.abort(); } catch (e) { /* ignore */ } }, timeoutMs);
    }
    if (opts.body !== undefined && opts.body !== null) {
      if (typeof opts.body === "string" || opts.raw) {
        init.body = opts.body;
      } else {
        init.headers["Content-Type"] = "application/json";
        init.body = JSON.stringify(opts.body);
      }
    }
    let resp;
    try {
      resp = await fetch(path, init);
    } catch (e) {
      const err = new Error("network");
      err.offline = true;
      throw err;
    }
    const text = await resp.text();
    let data = null;
    if (text) {
      try {
        data = JSON.parse(text);
      } catch (e) {
        data = text;
      }
    }
    if (!resp.ok) {
      const msg = (data && data.error) || (typeof data === "string" && data) || ("HTTP " + resp.status);
      const err = new Error(typeof msg === "string" ? msg.slice(0, 300) : "request failed");
      err.status = resp.status;
      err.payload = data;
      throw err;
    }
    /* 200 但响应体不是 JSON：状态码看着是成功，内容却是个空壳。
       面板停服那几秒，网关会直接甩回一段残片（实测 9 字节，状态码 200）。
       原样返回会把调用方骗进 then 分支 —— 升级收尾就是这么卡住的：
       探测「成功」了、拿不到版本号、一直等，而「立即重新加载」按钮只在
       失败分支里才出现，于是既没刷新也没有按钮。
       这里按失败抛出，让调用方走自己的重试分支。 */
    if (data !== null && typeof data !== "object") {
      const badErr = new Error("服务返回了非 JSON 内容（HTTP " + resp.status + "）");
      badErr.status = resp.status;
      badErr.code = "badBody";
      badErr.payload = {};
      throw badErr;
    }
    return data;
  }

  const API = {
    base: BASE,
    request: request,

    /* ---- liveness / engine ---- */
    /* opts 可选：升级收尾的探测要带 timeout，见 request() 里的说明。 */
    health: function (opts) { return request(BASE + "/health", opts); },
    coreStatus: function () { return request(BASE + "/core/status"); },
    core: function (op) { return request(BASE + "/core/" + op, { method: "POST", body: {} }); },

    /* ---- overview ---- */
    overview: function () { return request(BASE + "/overview"); },
    diagnostics: function () { return request(BASE + "/diagnostics"); },

    /* ---- transfers ---- */
    /* type "all" merges downloads and uploads into one list (the panel keeps a
       single task table); "download" / "upload" still return one side only. */
    transfers: function (type) { return request(BASE + "/transfers" + qs({ type: type || "all" })); },
    transferDetail: function (hash) { return request(BASE + "/transfers/" + encodeURIComponent(hash)); },
    transferAction: function (hash, action, priority) {
      const body = { action: action };
      if (priority) body.priority = priority;
      return request(BASE + "/transfers/" + encodeURIComponent(hash) + "/action", { method: "POST", body: body });
    },
    transferApply: function (hashes, action, deleteData) {
      const body = { hashes: hashes, action: action };
      // action "delete" only: keep the temp data on disk unless asked otherwise
      if (action === "delete") body.delete_data = !!deleteData;
      return request(BASE + "/transfers/apply", { method: "POST", body: body });
    },
    /* Deleting a transfer always goes through the batch endpoint - a single row
       passes a one-element array, so there is only one code path to keep in sync. */
    transferDelete: function (hashes, deleteData) {
      return this.transferApply(hashes, "delete", !!deleteData);
    },
    addLinks: function (links, category, paused) {
      return request(BASE + "/transfers/add", {
        method: "POST",
        body: { links: links, category: category || "", paused: !!paused },
      });
    },

    /* ---- servers ---- */
    servers: function () { return request(BASE + "/servers"); },
    serverConnect: function (ip, port) {
      return request(BASE + "/servers/connect", { method: "POST", body: { ip: ip, port: port } });
    },
    serverAdd: function (ip, port, name) {
      return request(BASE + "/servers/add", { method: "POST", body: { ip: ip, port: port, name: name || "" } });
    },
    serverRemove: function (ip, port) {
      return request(BASE + "/servers/remove", { method: "POST", body: { ip: ip, port: port } });
    },
    serverPriority: function (ip, port, priority) {
      return request(BASE + "/servers/priority", { method: "POST", body: { ip: ip, port: port, priority: priority } });
    },
    serversUpdate: function () { return request(BASE + "/servers/update", { method: "POST", body: {} }); },

    /* ---- kad ---- */
    kad: function () { return request(BASE + "/kad"); },
    kadBootstrap: function () { return request(BASE + "/kad/bootstrap", { method: "POST", body: {} }); },

    /* ---- shared files ---- */
    shared: function (force) {
      return request(BASE + "/shared" + (force ? "?force=1" : ""));
    },
    sharedProgress: function () { return request(BASE + "/shared/progress"); },
    sharedReload: function () { return request(BASE + "/shared/reload", { method: "POST", body: {} }); },

    /* ---- search ---- */
    searchStart: function (q, kind, method) {
      return request(BASE + "/search/start", {
        method: "POST",
        body: { q: q, kind: kind || "server", method: method || "name" },
      });
    },
    searchState: function (id) { return request(BASE + "/search/" + encodeURIComponent(id)); },
    searchStop: function (id) { return request(BASE + "/search/" + encodeURIComponent(id) + "/stop", { method: "POST", body: {} }); },
    searchDownload: function (id, hash) {
      return request(BASE + "/search/" + encodeURIComponent(id) + "/download", { method: "POST", body: { hash: hash } });
    },

    /* ---- stats / logs ---- */
    stats: function () { return request(BASE + "/stats"); },
    logs: function (limit) { return request(BASE + "/log" + qs({ limit: limit || 200 })); },

    /* ---- settings / prefs ---- */
    settings: function () { return request(BASE + "/settings"); },
    saveSettings: function (settings) {
      return request(BASE + "/settings", { method: "POST", body: { settings: settings } });
    },
    prefs: function () { return request(BASE + "/prefs"); },

    /* ---- notifications ---- */
    notify: function () { return request(BASE + "/notify"); },
    notifySettings: function (settings) {
      return request(BASE + "/notify/settings", { method: "POST", body: { settings: settings } });
    },
    notifyChannel: function (channel) {
      return request(BASE + "/notify/channel", { method: "POST", body: channel });
    },
    notifyTest: function (id) {
      return request(BASE + "/notify/test", { method: "POST", body: { id: id } });
    },
    notifyLog: function (limit) {
      return request(BASE + "/notify/log" + (limit ? "?limit=" + encodeURIComponent(limit) : ""));
    },
    clearNotifyLog: function () {
      return request(BASE + "/notify/log", { method: "DELETE" });
    },

    /* ---- backup ---- */
    exportUrl: BASE + "/backup/export",
    backupStatus: function () { return request(BASE + "/backup/status"); },
    backupRun: function () { return request(BASE + "/backup/run", { method: "POST", body: {} }); },
    backupToFolder: function () {
      return request(BASE + "/backup/to-folder", { method: "POST", body: {} });
    },
    backupImport: function (file) {
      return request(BASE + "/backup/import", {
        method: "POST", raw: true, body: file,
        headers: { "Content-Type": "application/json" },
      });
    },
    backupRestore: function (name) {
      return request(BASE + "/backup/restore", { method: "POST", body: { name: name } });
    },
    backupDelete: function (name) {
      return request(BASE + "/backup/delete", { method: "POST", body: { name: name } });
    },

    /* ---- maintenance ---- */
    maintenanceStorage: function () { return request(BASE + "/maintenance/storage"); },
    maintenanceCleanup: function (target, extra) {
      const body = Object.assign({ target: target }, extra || {});
      return request(BASE + "/maintenance/cleanup", { method: "POST", body: body });
    },

    /* ---- update ---- */
    updateCheck: function (force) { return request(BASE + "/update/check" + (force ? "?force=1" : "")); },
    /* 把界面上已经查到的安装包信息一并带过去：后端据此免掉一次网络往返，
       否则点下「一键更新」后还要空等一段看不到任何字节的检查。

       只带资产的下载地址 —— info.url 是 Release 网页地址，不是安装包。 */
    installUpdate: function (info) {
      const body = {};
      if (info) {
        if (info.latest) body.version = info.latest;
        const assets = (info.assets || []).filter(function (a) {
          return String((a && a.name) || "").toLowerCase().endsWith(".fpk");
        });
        let picked = null;
        for (const a of assets) {
          if (String(a.name).indexOf("-all") >= 0) { picked = a; break; }
        }
        if (!picked) {
          for (const a of assets) {
            if (String(a.name).indexOf("-x86") >= 0) { picked = a; break; }
          }
        }
        if (!picked && assets.length) picked = assets[0];
        if (picked) { body.name = picked.name; body.url = picked.url; }
      }
      return request(BASE + "/update/install", { method: "POST", body: body });
    },
    updateProgress: function () { return request(BASE + "/update/progress"); },

    /* ---- 引擎临时目录迁移（后台任务，先 POST 再轮询状态） ---- */
    migrateTemp: function (from, to) {
      return request(BASE + "/engine/temp-migrate",
        { method: "POST", body: { from: from, to: to } });
    },
    migrateTempState: function () { return request(BASE + "/engine/temp-migrate"); },
  };

  window.EMU_API = API;
})();
