#!/usr/bin/env python
import os
import sys

# Set up the path
sys.path.insert(0, 'D:\\Projects\\copilot-edu')

# Set Django settings
os.environ['DJANGO_SETTINGS_MODULE'] = 'config.settings.seeddev'

# Add venv site-packages to path
venv_site_packages = r'D:\Projects\copilot-edu\.venv\Lib\site-packages'
if venv_site_packages not in sys.path:
    sys.path.insert(0, venv_site_packages)

import django
django.setup()

from django.core.management import call_command

if __name__ == '__main__':
    print("Seeding demo data...")
    call_command('seed_demo', '--dataset', 'it_center', '--seed')
    print("Done!")