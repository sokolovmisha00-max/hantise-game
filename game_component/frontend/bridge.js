/* Bridge between the Streamlit component protocol and the nested game iframe. */
(function () {
  "use strict";

  var frame = document.getElementById("game-frame");
  var errorBox = document.getElementById("boot-error");
  var reloadBtn = document.getElementById("reload-btn");

  var TOKEN = Math.random().toString(36).slice(2) + Date.now().toString(36);
  var seq = 0;
  var booted = false;
  var loaded = false;
  var pending = null;
  var role = "host";
  var player = null;
  var htmlRequested = false;

  function send(message) {
    try {
      window.parent.postMessage(message, "*");
    } catch (error) { /* ignore */ }
  }

  function sendStreamlit(type, payload) {
    var message = { isStreamlitMessage: true, type: type };
    if (payload) {
      for (var key in payload) {
        if (Object.prototype.hasOwnProperty.call(payload, key)) message[key] = payload[key];
      }
    }
    send(message);
  }

  function viewportHeight() {
    var parentHeight = 800;
    try {
      parentHeight = window.parent.innerHeight || window.innerHeight || 800;
    } catch (error) {
      parentHeight = window.innerHeight || 800;
    }
    var top = 0;
    try {
      if (window.frameElement && window.frameElement.getBoundingClientRect) {
        top = window.frameElement.getBoundingClientRect().top || 0;
      }
    } catch (error) { /* keep zero */ }
    return Math.max(520, Math.min(1000, Math.round(parentHeight - Math.max(0, top))));
  }

  function setFrameHeight() {
    sendStreamlit("streamlit:setFrameHeight", { height: viewportHeight() });
  }

  function sendValue(value) {
    sendStreamlit("streamlit:setComponentValue", { value: value });
  }

  function readLocation(args) {
    var href = location.href;
    var search = location.search || "";
    try {
      href = window.parent.location.href;
      search = window.parent.location.search || "";
    } catch (error) { /* keep own location */ }
    var base = (args && args.baseUrl) ? String(args.baseUrl) : "";
    if (!base) {
      try {
        var parsed = new URL(href);
        parsed.hash = "";
        parsed.search = "";
        base = parsed.toString();
      } catch (error) { base = href; }
    }
    try {
      var b = new URL(base, "https://hantise-game.streamlit.app/");
      if (b.pathname.indexOf("/~/component/") !== -1 || b.pathname.indexOf("/component/") !== -1) {
        base = "https://hantise-game.streamlit.app/";
      } else {
        b.hash = ""; b.search = ""; base = b.toString();
      }
    } catch (e) { base = "https://hantise-game.streamlit.app/"; }
    return { base: base || "https://hantise-game.streamlit.app/", search: search };
  }

  function bootGame(html, args) {
    if (errorBox) errorBox.classList.remove("is-visible");
    var locationInfo = readLocation(args || {});
    var params = new URLSearchParams(locationInfo.search || "");
    role = args.senderRole || (params.has("player") || params.has("role") || params.has("card") ? "player" : "host");
    player = args.senderPlayer != null
      ? args.senderPlayer
      : (params.get("player") ? Number(params.get("player")) : null);

    var boot = {
      componentMode: true,
      baseUrl: locationInfo.base,
      search: locationInfo.search,
      senderRole: role,
      senderPlayer: player,
      serverState: args.serverState || null,
      serverRev: args.serverRev || 0
    };

    var script = "<script>(function(){window.__componentMode=true;" +
      "window.__gameBaseUrl=" + JSON.stringify(boot.baseUrl) + ";" +
      "window.__gameSearch=" + JSON.stringify(boot.search) + ";" +
      "window.__senderRole=" + JSON.stringify(boot.senderRole) + ";" +
      "window.__senderPlayer=" + JSON.stringify(boot.senderPlayer) + ";" +
      "window.__serverState=" + JSON.stringify(boot.serverState) + ";" +
      "window.__serverRev=" + JSON.stringify(boot.serverRev) + ";" +
      "})();<\/script>";

    var patched = html;
    if (patched.indexOf("<head>") !== -1) {
      patched = patched.replace("<head>", "<head>" + script);
    } else {
      patched = script + patched;
    }

    booted = true;
    frame.addEventListener("load", onFrameLoad);
    frame.srcdoc = patched;
  }

  function onFrameLoad() {
    loaded = true;
    setFrameHeight();
    if (pending) {
      var next = pending;
      pending = null;
      applyServerState(next.state, next.rev);
    }
  }

  function applyServerState(state, rev) {
    if (!booted || !loaded) {
      pending = { state: state, rev: rev };
      return;
    }
    try {
      if (frame.contentWindow && typeof frame.contentWindow.__applyServerState === "function") {
        frame.contentWindow.__applyServerState(state && state.room, state, Number(rev) || 0);
      } else {
        pending = { state: state, rev: rev };
      }
    } catch (error) {
      pending = { state: state, rev: rev };
    }
  }

  function handleGameMessage(data) {
    if (!data || typeof data !== "object") return;

    if (data.type === "room-save") {
      seq += 1;
      sendValue({
        type: "room-save",
        token: TOKEN,
        seq: seq,
        room: data.room,
        state: data.state || null,
        statusOverrides: data.statusOverrides || null,
        senderRole: data.role || role,
        senderPlayer: data.player != null ? data.player : player,
        at: Date.now()
      });
      return;
    }

    if (data.type === "session-reset") {
      seq += 1;
      sendValue({
        type: "session-reset",
        token: TOKEN,
        seq: seq,
        at: Date.now()
      });
      return;
    }

    if (data.type === "url-update" && typeof data.url === "string") {
      try {
        window.parent.history.replaceState(null, "", data.url);
      } catch (error) { /* ignore */ }
    }
  }

  window.addEventListener("message", function (event) {
    var data = event.data;
    if (!data || typeof data !== "object") return;

    if (data.type === "streamlit:render" && event.source === window.parent) {
      var args = data.args || {};
      if (!booted) {
        if (args.html) {
          bootGame(args.html, args);
        } else {
          if (!htmlRequested) {
            htmlRequested = true;
            seq += 1;
            sendValue({ type: "need-html", token: TOKEN, seq: seq, at: Date.now() });
          }
          if (errorBox) errorBox.classList.add("is-visible");
        }
      } else {
        applyServerState(args.serverState || null, args.serverRev || 0);
      }
      return;
    }

    if (frame.contentWindow && event.source === frame.contentWindow) {
      handleGameMessage(data);
    }
  });

  if (reloadBtn) {
    reloadBtn.addEventListener("click", function () {
      try {
        window.parent.location.reload();
      } catch (error) {
        location.reload();
      }
    });
  }

  window.addEventListener("resize", setFrameHeight);
  setFrameHeight();
  sendStreamlit("streamlit:componentReady", { apiVersion: 1 });
  window.setTimeout(setFrameHeight, 200);
  window.setTimeout(setFrameHeight, 800);
})();
