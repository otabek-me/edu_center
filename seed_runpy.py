import sys
import os

# Add the project directory to path
sys.path.insert(0, r'D:\Projects\copilot-edu')

# Add venv site-packages to path
venv_site = r'D:\Projects\copilot-edu\.venv\Lib\site-packages'
if venv_site not in sys.path:
    sys.path.insert(0, venv_site)

# Add installations Python as last resort (should not be needed)
install_python = r'D:\installations\Python'
if install_python not in sys.path:
    sys.path.append(install_python)

# Import Django's command runner
from django.core.management import execute_from_command_line

# Set up the environment
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings.seeddev')

# Manually call manage.py's main function
if __name__ == '__main__':
    # Replicate what manage.py does
    import django
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings.seeddev')
    django.setup()
    
    from django.core.management import call_command
    call_command('seed_demo', '--dataset', 'it_center', '--seed')
    print("Done! Demo data loaded successfully.")