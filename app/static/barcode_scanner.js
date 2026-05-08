/**
 * Quayt — Barkod Tarama (Faz 23 prep)
 *
 * Iki yontem destekleniyor:
 *  1. Native BarcodeDetector API (Chrome Android, Edge) — onerilen
 *  2. Hardware barcode scanner (klavye gibi davranir, key event injekte)
 *
 * Kullanim:
 *   await BarcodeScanner.start(videoElement, (code) => {
 *     console.log('Barkod:', code);
 *   });
 *   BarcodeScanner.stop();
 *
 *   // Hardware scanner (Zebra TC22 vb.)
 *   BarcodeScanner.listenHardware((code) => {
 *     console.log('Hardware barkod:', code);
 *   });
 */

(function() {
    'use strict';

    let _stream = null;
    let _detector = null;
    let _scanning = false;

    const isSupported = () => 'BarcodeDetector' in window;

    async function getFormats() {
        if (!isSupported()) return [];
        return await BarcodeDetector.getSupportedFormats();
    }

    async function start(videoElement, onDetect, opts) {
        opts = opts || {};
        if (!isSupported()) {
            throw new Error('BarcodeDetector desteklenmiyor (Chrome Android önerilir)');
        }

        const formats = opts.formats || [
            'code_128', 'code_39', 'ean_13', 'ean_8',
            'qr_code', 'data_matrix', 'pdf417', 'itf',
        ];

        _detector = new BarcodeDetector({formats});

        _stream = await navigator.mediaDevices.getUserMedia({
            video: {facingMode: 'environment'},  // Arka kamera (saha)
        });
        videoElement.srcObject = _stream;
        await videoElement.play();

        _scanning = true;
        let lastCode = null;
        let lastTime = 0;

        async function loop() {
            if (!_scanning) return;
            try {
                const codes = await _detector.detect(videoElement);
                if (codes.length > 0) {
                    const code = codes[0].rawValue;
                    const now = Date.now();
                    // Debounce — ayni barkod 2sn icinde tekrar bildirme
                    if (code !== lastCode || now - lastTime > 2000) {
                        lastCode = code;
                        lastTime = now;
                        onDetect(code, codes[0]);
                    }
                }
            } catch (e) { /* ignore */ }
            requestAnimationFrame(loop);
        }
        loop();
    }

    function stop() {
        _scanning = false;
        if (_stream) {
            _stream.getTracks().forEach(t => t.stop());
            _stream = null;
        }
    }

    // Hardware scanner (klavye gibi davranir — Zebra TC22, Honeywell vs.)
    function listenHardware(onScan, opts) {
        opts = opts || {};
        const minLen = opts.minLength || 5;
        const maxInterval = opts.maxInterval || 50;  // ms — fiziksel klavye yavas, scanner hizli

        let buf = '';
        let lastTime = 0;

        document.addEventListener('keydown', (e) => {
            // Input field icindeyse normal klavye
            const tag = (e.target.tagName || '').toLowerCase();
            if (tag === 'input' || tag === 'textarea' || tag === 'select') return;

            const now = Date.now();
            if (now - lastTime > 200) buf = '';
            lastTime = now;

            if (e.key === 'Enter' || e.key === 'Tab') {
                if (buf.length >= minLen) {
                    const code = buf;
                    buf = '';
                    onScan(code);
                    e.preventDefault();
                }
            } else if (e.key.length === 1) {
                buf += e.key;
            }
        });
    }

    window.BarcodeScanner = {
        isSupported, getFormats, start, stop, listenHardware,
    };
})();
