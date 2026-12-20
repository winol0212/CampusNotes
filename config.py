import os

basedir = os.path.abspath(os.path.dirname(__file__))

# Make sure instance folder always exists (fixes Windows "unable to open database file")
instance_path = os.path.join(basedir, 'instance')
os.makedirs(instance_path, exist_ok=True)

# Windows-safe SQLite path (forward slashes)
db_path = os.path.join(instance_path, 'campusnotes.db').replace('\\', '/')

class Config:
    SECRET_KEY = os.environ.get('SECRET_KEY') or 'dev-only-change-me'
    SQLALCHEMY_DATABASE_URI = os.environ.get('DATABASE_URL') or f'sqlite:///{db_path}'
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
