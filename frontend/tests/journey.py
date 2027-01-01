"""Local-only Django WSGI browser fixture; one connection, always rolled back."""
import json, os, secrets, subprocess, sys, tempfile
from pathlib import Path
from wsgiref.simple_server import make_server, WSGIRequestHandler
from uuid import uuid4

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root.parent/'backend'))
os.environ['DJANGO_SETTINGS_MODULE']='config.settings.test'
os.environ['POSTGRES_DB']='chapino_frontend_qa'
import django
django.setup()
from django.conf import settings
from django.core import signals
from django.core.wsgi import get_wsgi_application
from django.db import connection, transaction, close_old_connections
from django.test import TestCase
from tests.orders_helpers import grant_order_permissions, make_order_customer, make_published_rule
from tests.utils import create_staff,last_sms_code
from tests.pricing_helpers import grant_pricing_permissions
from tests.catalog_helpers import make_product
from apps.catalog.models import ProductAttribute
from apps.notifications.sms.mock import MockSMSProvider

assert connection.settings_dict['HOST'] in ('127.0.0.1','localhost')
assert connection.settings_dict['ENGINE'].endswith('postgresql')
with connection.cursor() as cursor:
    cursor.execute('SELECT current_database(), inet_server_addr()')
    if cursor.fetchone() != ('chapino_frontend_qa', '127.0.0.1'):
        raise RuntimeError('Journey requires the dedicated local QA database')
assert settings.SMS_PROVIDER.endswith('.MockSMSProvider') and settings.CELERY_TASK_ALWAYS_EAGER
signals.request_started.disconnect(close_old_connections)
signals.request_finished.disconnect(close_old_connections)
app=get_wsgi_application()
@django.dispatch.receiver(signals.got_request_exception)
def report(sender, **kw):
    import traceback
    error=sys.exception()
    print(type(error).__name__,[(os.path.basename(f.filename),f.lineno) for f in traceback.extract_tb(error.__traceback__)[-4:]],flush=True)
class Quiet(WSGIRequestHandler):
    def log_message(self,*args): pass

def serve(env,start):
    before=len(MockSMSProvider.outbox)
    def record_status(status, headers, exc_info=None):
        # Streaming downloads return a WSGI FileWrapper without status_code.
        if status.startswith('5'):
            transaction.set_rollback(True)
        return start(status, headers, exc_info)
    with transaction.atomic(), TestCase.captureOnCommitCallbacks(execute=True):
        response=app(env,record_status)
    if len(MockSMSProvider.outbox)>before:
        browser.stdin.write(last_sms_code()+'\n')
        browser.stdin.flush()
    return response

with tempfile.TemporaryDirectory() as directory, transaction.atomic(), make_server('127.0.0.1',8105,serve,handler_class=Quiet) as server:
    settings.PRIVATE_MEDIA_ROOT=Path(directory)
    customer=make_order_customer()
    password=secrets.token_urlsafe(25)
    staff=create_staff('qa-'+uuid4().hex,password=password,phone_number='0912'+str(secrets.randbelow(10000000)).zfill(7))
    grant_pricing_permissions(staff,'view_pricequoterequest','change_pricequoterequest','view_pricequote','add_pricequote')
    grant_order_permissions(staff,'view_order','review_order_cancellation')
    product=make_published_rule().rule.product
    product.is_published=True
    product.save(update_fields=['is_published'])
    ProductAttribute.objects.create(product=product,code='finish',label='Finish',data_type='single_choice',options=['matte','gloss'],is_required=True)
    unavailable=make_product(is_published=True,availability_status='out_of_stock')
    browser=subprocess.Popen(['node','tests/journey.mjs',*sys.argv[1:]],cwd=root,stdin=subprocess.PIPE,text=True)
    try:
        browser.stdin.write(json.dumps(dict(phone=customer.user.phone_number,user=staff.username,password=password,product=str(product.id),unavailable=str(unavailable.id)))+'\n')
        browser.stdin.flush()
        server.timeout=.25
        while browser.poll() is None: server.handle_request()
    finally:
        if browser.poll() is None: browser.terminate()
        transaction.set_rollback(True)
    sys.exit(browser.returncode)
