from .settings import *

del STATICFILES_STORAGE
if 'DEFAULT_FILE_STORAGE' in globals():
    del DEFAULT_FILE_STORAGE

DATABASES = {'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}
SECRET_KEY = 'django-insecure-isolated-test-settings-only'
DEBUG = False
STORAGES = {
    'default': {'BACKEND': 'django.core.files.storage.InMemoryStorage'},
    'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'},
}
EMAIL_BACKEND = 'django.core.mail.backends.locmem.EmailBackend'
EMAIL_NOTIFICATIONS_ENABLED = False
WHATSAPP_NOTIFICATIONS_ENABLED = False
GEMINI_API_KEY = ''
SITE_URL = 'http://testserver'
CACHES = {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}}
