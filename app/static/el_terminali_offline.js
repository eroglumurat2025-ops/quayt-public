/**
 * Quayt — El Terminali Offline Queue (Faz 23 prep)
 *
 * IndexedDB ile offline action queue. Sinyal yoksa kayit IDB'ye eklenir,
 * sinyal gelince otomatik sync.
 *
 * Kullanim:
 *   await ElTerminaliQueue.add({type: 'gate-in', payload: {...}});
 *   ElTerminaliQueue.startSync();  // Background sync
 */

(function() {
    'use strict';

    const DB_NAME = 'quayt-el-terminali';
    const DB_VERSION = 1;
    const STORE = 'queue';

    let _db = null;

    async function openDB() {
        if (_db) return _db;
        return new Promise((resolve, reject) => {
            const req = indexedDB.open(DB_NAME, DB_VERSION);
            req.onupgradeneeded = (e) => {
                const db = e.target.result;
                if (!db.objectStoreNames.contains(STORE)) {
                    const store = db.createObjectStore(STORE, {
                        keyPath: 'id', autoIncrement: true,
                    });
                    store.createIndex('status', 'status');
                    store.createIndex('created_at', 'created_at');
                }
            };
            req.onsuccess = () => { _db = req.result; resolve(_db); };
            req.onerror = () => reject(req.error);
        });
    }

    async function add(action) {
        const db = await openDB();
        return new Promise((resolve, reject) => {
            const tx = db.transaction(STORE, 'readwrite');
            const req = tx.objectStore(STORE).add({
                ...action,
                status: 'pending',
                created_at: Date.now(),
                retry_count: 0,
            });
            req.onsuccess = () => resolve(req.result);
            req.onerror = () => reject(req.error);
        });
    }

    async function getPending() {
        const db = await openDB();
        return new Promise((resolve, reject) => {
            const tx = db.transaction(STORE, 'readonly');
            const idx = tx.objectStore(STORE).index('status');
            const req = idx.getAll('pending');
            req.onsuccess = () => resolve(req.result);
            req.onerror = () => reject(req.error);
        });
    }

    async function update(id, data) {
        const db = await openDB();
        return new Promise((resolve, reject) => {
            const tx = db.transaction(STORE, 'readwrite');
            const store = tx.objectStore(STORE);
            const req = store.get(id);
            req.onsuccess = () => {
                const item = req.result;
                if (!item) return resolve(false);
                Object.assign(item, data);
                store.put(item).onsuccess = () => resolve(true);
            };
            req.onerror = () => reject(req.error);
        });
    }

    async function remove(id) {
        const db = await openDB();
        return new Promise((resolve) => {
            const tx = db.transaction(STORE, 'readwrite');
            tx.objectStore(STORE).delete(id);
            tx.oncomplete = () => resolve(true);
        });
    }

    async function count() {
        const items = await getPending();
        return items.length;
    }

    let _syncing = false;
    async function syncNow() {
        if (_syncing) return;
        if (!navigator.onLine) return;
        _syncing = true;
        try {
            const items = await getPending();
            let success = 0, failed = 0;
            for (const item of items) {
                try {
                    const res = await fetch(item.url, {
                        method: item.method || 'POST',
                        headers: {'Content-Type': 'application/json'},
                        body: JSON.stringify(item.payload),
                    });
                    if (res.ok) {
                        await remove(item.id);
                        success++;
                    } else {
                        await update(item.id, {
                            retry_count: (item.retry_count || 0) + 1,
                            last_error: `HTTP ${res.status}`,
                        });
                        failed++;
                    }
                } catch (e) {
                    await update(item.id, {
                        retry_count: (item.retry_count || 0) + 1,
                        last_error: e.message,
                    });
                    failed++;
                }
            }
            return {success, failed};
        } finally {
            _syncing = false;
        }
    }

    // Auto-sync: online'a geçince + her 30sn'de bir
    function startSync() {
        window.addEventListener('online', () => {
            console.log('[ElTerminali] Online — sync triggered');
            syncNow();
        });
        setInterval(syncNow, 30000);
        if (navigator.onLine) syncNow();
    }

    window.ElTerminaliQueue = {
        add, getPending, count, syncNow, startSync,
    };
})();
