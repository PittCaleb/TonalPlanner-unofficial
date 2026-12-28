// The workout history kept in this browser between visits (IndexedDB), one copy per Tonal account. It's never sent
// anywhere. It's base64 only so it can't be read at a glance: that's not encryption, and anyone who can use this
// browser profile can decode it. Everything here quietly does nothing when the browser has no storage to give.
(function () {
  "use strict";

  var DB = "tonalplanner", STORE = "history";

  // Runs work(store) and resolves with its request's result, or null if anything goes wrong.
  function withStore(mode, work) {
    return new Promise(function (resolve) {
      var open;
      try { open = window.indexedDB.open(DB, 1); } catch (e) { resolve(null); return; }
      open.onupgradeneeded = function () { open.result.createObjectStore(STORE, { keyPath: "userId" }); };
      open.onerror = open.onblocked = function () { resolve(null); };
      open.onsuccess = function () {
        var db = open.result, request;
        function done(value) { db.close(); resolve(value); }
        try {
          var tx = db.transaction(STORE, mode);
          request = work(tx.objectStore(STORE));
          tx.oncomplete = function () { done(request.result === undefined ? null : request.result); };
          tx.onerror = tx.onabort = function () { done(null); };
        } catch (e) { done(null); }
      };
    });
  }

  function encode(text) {
    var bytes = new TextEncoder().encode(text), parts = [];
    for (var i = 0; i < bytes.length; i += 32768) parts.push(String.fromCharCode.apply(null, bytes.subarray(i, i + 32768)));
    return window.btoa(parts.join(""));
  }

  function decode(base64) {
    var binary = window.atob(base64), bytes = new Uint8Array(binary.length);
    for (var i = 0; i < binary.length; i++) bytes[i] = binary.charCodeAt(i);
    return new TextDecoder().decode(bytes);
  }

  function get(userId) {
    return withStore("readonly", function (store) { return store.get(userId); }).then(function (record) {
      try { return record ? JSON.parse(decode(record.data)) : null; } catch (e) { return null; }
    });
  }

  function has(userId) {
    return withStore("readonly", function (store) { return store.count(userId); }).then(function (n) { return n > 0; });
  }

  function put(userId, data) {
    var record;
    try { record = { userId: userId, data: encode(JSON.stringify(data)) }; } catch (e) { return Promise.resolve(null); }
    return withStore("readwrite", function (store) { return store.put(record); });
  }

  function remove(userId) {
    return withStore("readwrite", function (store) { return store.delete(userId); });
  }

  window.TonalWebSavedHistory = { get: get, has: has, put: put, remove: remove };
})();
