"""Run with the backend venv; metadata inspection only, no database writes."""
import os, sys, json, re, uuid
from pathlib import Path
from types import SimpleNamespace

root = Path(__file__).resolve().parent
sys.path.insert(0, str(root.parent / 'backend'))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings.development')
import django
django.setup()
from django.urls import resolve
from drf_spectacular.generators import SchemaGenerator
from rest_framework.permissions import DjangoModelPermissions

spec = SchemaGenerator().get_schema(request=None, public=True)
(root/'schema.json').write_text(json.dumps(spec, ensure_ascii=False), encoding='utf8')
schemas = spec['components']['schemas']
ops = []
models = {}
def expand(field):
    f = field.copy()
    if 'allOf' in f:
        f.update(f.pop('allOf')[0])
    if '$ref' in f:
        name = f.pop('$ref').split('/')[-1]
        target = schemas[name]
        if 'enum' in target:
            f.update(target)
        else:
            f['model'] = name
            if name not in models:
                models[name] = {}
                models[name] = {k: dict(expand(v), required=k in target.get('required',[])) for k,v in target.get('properties',{}).items() if not v.get('readOnly')}
    if 'items' in f:
        f['items'] = expand(f['items'])
    for key in ('description','title','example'):
        f.pop(key,None)
    return f

shared_staff_permissions = {
    ('POST', 'support/messages/{id}/attachments/'): ['support.add_ticketattachment'],
    ('GET', 'support/attachments/{id}/download/'): ['support.view_ticketattachment'],
}
for path, methods in spec['paths'].items():
    route = path[8:]
    if not route or route.startswith(('health/', 'finance/gateway/', 'files/download-grants/')): continue
    staff = '/admin/' in '/'+route or (route.startswith(('customers/', 'customer-groups/', 'organizations/')) and '/me/' not in route)
    url = re.sub(r'\{index\}', '0', path)
    url = re.sub(r'\{[^}]+\}',str(uuid.uuid4()),url)
    resolved = resolve(url)
    for method, op in methods.items():
        verb = method.upper()
        view = resolved.func.cls(**resolved.func.initkwargs)
        view.request = SimpleNamespace(method=verb)
        view.kwargs = resolved.kwargs
        permissions = view.get_permissions()
        required = getattr(view,'required_permissions_by_method',{}).get(verb, getattr(view,'required_permissions',[]))
        for key in dir(view):
            if key.startswith('required_') and key.endswith('_permission'):
                required = getattr(view,key)
        if isinstance(required,str): required = [required]
        for perm in permissions:
            if isinstance(perm,DjangoModelPermissions):
                model = view.queryset.model if view.queryset is not None else view.serializer_class.Meta.model
                required = perm.get_required_permissions(verb,model)
        if route.startswith('prepress/admin/profiles/'):
            required = ['prepress.view_prepressprofile' if verb=='GET' else 'prepress.manage_prepressprofile']
        if staff and not required: raise ValueError((verb,route))
        if 'material-usages/' in route or '/waste/' in route:
            if verb == 'POST': required = list(required)+['inventory.consume_stock']
        params = op.get('parameters',[])
        content = op.get('requestBody',{}).get('content',{})
        body = expand(next(iter(content.values()),{}).get('schema',{}))
        entry=dict(path=route,method=verb,staff=staff,permissions=required or [],
                   model=body.get('model',''),key=any(x['name']=='Idempotency-Key' for x in params),
                   query=[x['name'] for x in params if x['in']=='query'])
        shared=shared_staff_permissions.get((verb,route))
        if shared:
            if staff or entry['permissions']:
                raise ValueError((verb,route,'shared endpoint must not be staff-only'))
            entry['staff_permissions']=shared
        ops.append(entry)
(root/'lib').mkdir(exist_ok=True)
(root/'lib/contract.json').write_text(json.dumps(dict(ops=ops,models=models),ensure_ascii=False,indent=1),encoding='utf8')
print(len(ops),'operations;',len(models),'input models')
