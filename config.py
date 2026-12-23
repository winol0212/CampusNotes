import os

basedir = os.path.abspath(os.path.dirname(__file__))

# Make sure instance folder always exists (fixes Windows "unable to open database file")
instance_path = os.path.join(basedir, 'instance')
os.makedirs(instance_path, exist_ok=True)

# Windows-safe SQLite path (forward slashes). SQLite is ALWAYS the primary
# database. Neon Postgres (NEON_DATABASE_URL / BACKUP_DATABASE_URL) is only a
# secondary backup of this file -- see backup.py. It is never used as the
# app's database, so a postgres:// DATABASE_URL is ignored on purpose.
db_path = (os.environ.get('SQLITE_DB_PATH')
           or os.path.join(instance_path, 'campusnotes.db')).replace('\\', '/')

_database_url = os.environ.get('DATABASE_URL') or ''
if _database_url.startswith('sqlite:///'):
    # Keep the backup module pointed at the same file SQLAlchemy opens.
    _rel = _database_url[len('sqlite:///'):]
    db_path = (_rel if os.path.isabs(_rel)
               else os.path.join(instance_path, _rel)).replace('\\', '/')
if _database_url and not _database_url.startswith('sqlite:'):
    print('[config] ignoring non-SQLite DATABASE_URL: SQLite is primary, '
          'Neon is backup-only (set NEON_DATABASE_URL for backups)')

class Config:
    SECRET_KEY = os.environ.get('SECRET_KEY') or 'dev-only-change-me'
    SQLALCHEMY_DATABASE_URI = (_database_url if _database_url.startswith('sqlite:')
                               else f'sqlite:///{db_path}')
    SQLITE_DB_PATH = db_path
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    UPLOAD_FOLDER = os.path.join(basedir, 'static', 'uploads')
    MAX_CONTENT_LENGTH = 16 * 1024 * 1024  # 16 MB
    ALLOWED_EXTENSIONS = {'pdf', 'doc', 'docx', 'ppt', 'pptx', 'txt'}
    
    # Mail settings (demo)
    MAIL_SERVER = 'smtp.gmail.com'
    MAIL_PORT = 587
    MAIL_USE_TLS = True
    MAIL_USERNAME = os.environ.get('MAIL_USERNAME')
    MAIL_PASSWORD = os.environ.get('MAIL_PASSWORD')
    
    # AI settings
    AI_ENABLED = True
