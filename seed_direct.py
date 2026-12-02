#!/usr/bin/env python
import os
import sys
import django

# Set up paths manually
sys.path.insert(0, r'D:\Projects\copilot-edu')

# Set Django settings environment variable
os.environ['DJANGO_SETTINGS_MODULE'] = 'config.settings.seeddev'

# Manually add venv site-packages to path
venv_site = r'D:\Projects\copilot-edu\.venv\Lib\site-packages'
if venv_site not in sys.path:
    sys.path.insert(0, venv_site)

# Also add installations Python if needed (last resort)
install_python = r'D:\installations\Python'
if install_python not in sys.path:
    sys.path.append(install_python)

# Setup Django
django.setup()

# Now import and run the seed command
from django.core.management import call_command

if __name__ == '__main__':
    print("Seeding demo data directly...")
    call_command('seed_demo', '--dataset', 'it_center', '--seed')
    print("Done! Demo data loaded successfully.")