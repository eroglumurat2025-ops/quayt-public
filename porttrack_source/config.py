import os

BASE_DIR = os.path.abspath(os.path.dirname(__file__))

# SECRET_KEY — sabit olmalı, her başlatmada değişmemeli
# İlk çalıştırmada otomatik oluşturulur ve dosyaya kaydedilir
_key_file = os.path.join(BASE_DIR, '.secret_key')
if os.path.exists(_key_file):
    with open(_key_file, 'r') as f:
        _secret = f.read().strip()
else:
    import secrets
    _secret = secrets.token_hex(32)
    # Dosya oluştur ve sadece sahibine okuma/yazma izni ver
    fd = os.open(_key_file, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w') as f:
        f.write(_secret)

class Config:
    SECRET_KEY   = _secret
    DATABASE     = os.path.join(BASE_DIR, 'porttrack.db')
    RAPOR_KLASOR = os.path.join(BASE_DIR, 'raporlar')
    LIMAN_ADI    = 'İzmir Alsancak Liman İşletmesi'
    TARIFE_YILI  = '2025'
    GENELGE      = 'Alport L/2024-1'
