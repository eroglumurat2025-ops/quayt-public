"""
PortTrack — Native Pencere Launcher
PyWebView ile Flask uygulamasını native pencerede açar.
Kullanım: py launcher.py
"""

import sys
import os
import threading
import socket
import time

# Çalışma dizinini bu dosyanın bulunduğu klasör yap
os.chdir(os.path.dirname(os.path.abspath(__file__)))


def port_bos_mu(port):
    """Port kullanılabilir mi kontrol et"""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        return s.connect_ex(('127.0.0.1', port)) != 0


def flask_baslat():
    """Flask uygulamasını arka plan thread'inde başlat"""
    from app import app
    from database import init_db
    init_db()

    # Konsol çıktısını azalt
    import logging
    log = logging.getLogger('werkzeug')
    log.setLevel(logging.WARNING)

    app.run(host='127.0.0.1', port=5000, debug=False, use_reloader=False)


def ana():
    """Ana fonksiyon — Flask + PyWebView"""

    # PyWebView kontrolü
    try:
        import webview
    except ImportError:
        print("PyWebView kuruluyor...")
        os.system(f'"{sys.executable}" -m pip install pywebview --quiet')
        import webview

    # Port kontrolü
    if not port_bos_mu(5000):
        print("⚠ Port 5000 zaten kullanılıyor!")
        print("  Başka bir PortTrack çalışıyor olabilir.")
        input("  Kapatıp tekrar deneyin. Enter'a basın...")
        sys.exit(1)

    # Flask'ı arka planda başlat
    flask_thread = threading.Thread(target=flask_baslat, daemon=True)
    flask_thread.start()

    # Flask'ın hazır olmasını bekle
    print("PortTrack başlatılıyor...")
    for i in range(50):  # max 5 saniye
        time.sleep(0.1)
        if not port_bos_mu(5000):
            break
    else:
        print("⚠ Flask başlatılamadı!")
        sys.exit(1)

    # İkon yolunu belirle
    ikon_yolu = os.path.join(os.path.dirname(__file__), 'static', 'img', 'porttrack.ico')
    if not os.path.exists(ikon_yolu):
        ikon_yolu = None

    # Ağ bilgisini göster
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(('8.8.8.8', 80))
        local_ip = s.getsockname()[0]
        s.close()
    except Exception:
        local_ip = '127.0.0.1'

    print(f"\n  PortTrack — İzmir Alsancak Liman Sistemi")
    print(f"  Ağdaki diğer PC: http://{local_ip}:5000")
    print(f"  Pencereyi kapatınca uygulama kapanır.\n")

    # Native pencere aç
    pencere = webview.create_window(
        title='PortTrack — İzmir Alsancak Liman Sistemi',
        url='http://127.0.0.1:5000',
        width=1400,
        height=900,
        min_size=(1024, 600),
        resizable=True,
        text_select=True,
    )

    # Pencereyi başlat (bu satır pencere kapanana kadar bloklar)
    webview.start(debug=False)

    print("PortTrack kapatıldı.")
    sys.exit(0)


if __name__ == '__main__':
    ana()
