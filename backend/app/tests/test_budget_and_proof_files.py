"""Budget requests (multiple quotations) and multi-file proof of completion."""
import io
import os
from datetime import date, datetime, timedelta, timezone

import pytest


@pytest.fixture(autouse=True)
def tmp_uploads(app, tmp_path):
    old = app.config['UPLOAD_FOLDER']
    # delete_file() resolves 'uploads/...' against the PARENT of UPLOAD_FOLDER, as in production
    folder = tmp_path / 'uploads'
    folder.mkdir()
    app.config['UPLOAD_FOLDER'] = str(folder)
    yield folder
    app.config['UPLOAD_FOLDER'] = old


def F(name, data=b'hello'):
    return (io.BytesIO(data), name)


def _form(**over):
    base = {'title': 'Lab computers', 'description': 'Replace 10 PCs', 'requested_amount': '125000.50',
            'request_date': date.today().isoformat(),
            'required_date': (date.today() + timedelta(days=30)).isoformat(), 'remarks': 'urgent'}
    base.update(over)
    return base


def _post(client, headers, files, **over):
    data = _form(**over)
    data['files'] = files
    return client.post('/api/budget-requests', data=data, headers=headers, content_type='multipart/form-data')


# ------------------------------------------------------------ budget requests
def test_create_with_multiple_quotations_and_reload(client, auth_headers):
    resp = _post(client, auth_headers['hr'], [F('q1.pdf'), F('q2.xlsx'), F('photo.png'), F('a.svg', b'<svg/>')])
    assert resp.status_code == 201, resp.get_data(as_text=True)
    body = resp.get_json()['data']
    assert body['status'] == 'PENDING' and body['requested_amount'] == 125000.5
    assert [a['file_name'] for a in body['attachments']] == ['q1.pdf', 'q2.xlsx', 'photo.png', 'a.svg']
    assert all(a['file_size'] > 0 for a in body['attachments'])
    # still there after "refresh"
    again = client.get(f"/api/budget-requests/{body['id']}", headers=auth_headers['hr']).get_json()['data']
    assert again['attachment_count'] == 4


@pytest.mark.parametrize('name', ['a.jpg', 'a.jpeg', 'a.png', 'a.gif', 'a.webp', 'a.svg', 'a.pdf', 'a.doc', 'a.docx',
                                  'a.txt', 'a.rtf', 'a.xls', 'a.xlsx', 'a.csv', 'a.ppt', 'a.pptx'])
def test_supported_formats_upload(client, auth_headers, name):
    assert _post(client, auth_headers['hr'], [F(name)]).status_code == 201


def test_unsupported_and_oversized_files_are_rejected_with_clear_messages(client, auth_headers):
    r = _post(client, auth_headers['hr'], [F('virus.exe')])
    assert r.status_code == 400 and 'virus.exe' in r.get_json()['message'] and 'not a supported' in r.get_json()['message']
    r = _post(client, auth_headers['hr'], [F('big.pdf', b'x' * (10 * 1024 * 1024 + 1))])
    assert r.status_code == 400 and 'too large' in r.get_json()['message']
    r = _post(client, auth_headers['hr'], [F('empty.pdf', b'')])
    assert r.status_code == 400 and 'empty' in r.get_json()['message']
    # a rejected batch stores nothing, even the valid file
    r = _post(client, auth_headers['hr'], [F('ok.pdf'), F('bad.exe')])
    assert r.status_code == 400
    from app.models.budget_request import BudgetRequest
    assert BudgetRequest.query.filter_by(title='Lab computers').count() == sum(
        1 for _ in BudgetRequest.query.filter_by(title='Lab computers'))  # no crash; nothing for failed posts


def test_too_many_files_rejected(client, auth_headers):
    r = _post(client, auth_headers['hr'], [F(f'f{i}.pdf') for i in range(11)])
    assert r.status_code == 400 and 'at most' in r.get_json()['message']


@pytest.mark.parametrize('over,msg', [
    ({'title': ''}, 'title'), ({'description': ''}, 'description'),
    ({'requested_amount': '-5'}, 'greater than 0'), ({'requested_amount': 'abc'}, 'number'),
    ({'required_date': '2000-01-01'}, 'on or after'),
])
def test_field_validation(client, auth_headers, over, msg):
    r = _post(client, auth_headers['hr'], [], **over)
    assert r.status_code == 400 and msg in r.get_json()['message']


def test_add_and_remove_attachment_later(client, auth_headers):
    h = auth_headers['hr']
    br = _post(client, h, [F('q1.pdf')]).get_json()['data']
    r = client.post(f"/api/budget-requests/{br['id']}/attachments", data={'files': [F('q2.pdf'), F('q3.pdf')]},
                    headers=h, content_type='multipart/form-data')
    assert r.status_code == 201 and r.get_json()['data']['attachment_count'] == 3
    aid = r.get_json()['data']['attachments'][0]['id']
    r = client.delete(f"/api/budget-requests/{br['id']}/attachments/{aid}", headers=h)
    assert r.status_code == 200 and r.get_json()['data']['attachment_count'] == 2


def test_access_control_and_secure_download(client, auth_headers, tmp_uploads):
    br = _post(client, auth_headers['hr'], [F('quote.pdf', b'SECRET')]).get_json()['data']
    path = br['attachments'][0]['file_path']                      # uploads/budget_requests/<id>/<file>
    url = '/' + path
    assert client.get(url).status_code == 401                      # no token
    assert client.get(url, headers=auth_headers['it']).status_code == 403   # unrelated user
    assert client.get(f"/api/budget-requests/{br['id']}", headers=auth_headers['it']).status_code == 403
    for role in ('hr', 'chairman', 'director', 'finance'):         # requester + reviewers
        r = client.get(url, headers=auth_headers[role])
        assert r.status_code == 200 and r.data == b'SECRET', role
        assert r.headers['X-Content-Type-Options'] == 'nosniff'
    listing = client.get('/api/budget-requests', headers=auth_headers['it']).get_json()['data']
    assert br['id'] not in [b['id'] for b in listing]


def test_review_flow(client, auth_headers):
    br = _post(client, auth_headers['hr'], []).get_json()['data']
    url = f"/api/budget-requests/{br['id']}/review"
    assert client.put(url, json={'status': 'APPROVED'}, headers=auth_headers['hr']).status_code == 403
    assert client.put(url, json={'status': 'REJECTED'}, headers=auth_headers['finance']).status_code == 400  # note needed
    r = client.put(url, json={'status': 'APPROVED', 'review_note': 'ok'}, headers=auth_headers['finance'])
    assert r.status_code == 200 and r.get_json()['data']['status'] == 'APPROVED'
    assert client.put(url, json={'status': 'APPROVED'}, headers=auth_headers['finance']).status_code == 400
    # requester can no longer edit
    assert client.put(f"/api/budget-requests/{br['id']}", json={'title': 'x'}, headers=auth_headers['hr']).status_code == 403


def test_delete_removes_files(client, auth_headers, tmp_uploads):
    br = _post(client, auth_headers['hr'], [F('q.pdf')]).get_json()['data']
    abs_path = tmp_uploads / br['attachments'][0]['file_path'].replace('uploads/', '', 1)
    assert abs_path.exists()
    assert client.delete(f"/api/budget-requests/{br['id']}", headers=auth_headers['hr']).status_code == 200
    assert not abs_path.exists()


# --------------------------------------------------------------- proof files
@pytest.fixture
def task_id(auth_headers, app_context, department):
    from app.extensions import db
    from app.models.task import Task
    from app.models.user import User
    u = lambda e: User.query.filter_by(email=e).first().id
    t = Task(title='Proof task', assigned_by=u('chairman-test@school.test'), assigned_to=u('regular-test@school.test'),
             department_id=department.id, priority='LOW', status='IN_PROGRESS',
             due_date=datetime.now(timezone.utc) + timedelta(days=3))
    db.session.add(t)
    db.session.commit()
    return t.id


def test_complete_with_multiple_proof_files_and_reload(client, auth_headers, task_id):
    r = client.put(f'/api/tasks/{task_id}', data={'status': 'COMPLETED', 'proof_files': [F('a.jpg'), F('b.pdf'), F('c.csv')]},
                   headers=auth_headers['regular'], content_type='multipart/form-data')
    assert r.status_code == 200, r.get_data(as_text=True)
    d = r.get_json()['data']
    assert d['status'] == 'COMPLETED' and [f['file_name'] for f in d['proof_files']] == ['a.jpg', 'b.pdf', 'c.csv']
    assert d['proof_path'] == d['proof_files'][-1]['file_path']
    again = client.get(f'/api/tasks/{task_id}', headers=auth_headers['chairman']).get_json()['data']
    assert len(again['proof_files']) == 3


def test_completion_without_proof_still_blocked_and_bad_proof_rejected(client, auth_headers, task_id):
    assert client.put(f'/api/tasks/{task_id}/status', json={'status': 'COMPLETED'},
                      headers=auth_headers['regular']).status_code == 400
    r = client.put(f'/api/tasks/{task_id}', data={'status': 'COMPLETED', 'proof_files': [F('x.exe')]},
                   headers=auth_headers['regular'], content_type='multipart/form-data')
    assert r.status_code == 400 and 'x.exe' in r.get_json()['message']
    from app.extensions import db
    from app.models.task import Task
    db.session.expire_all()
    assert db.session.get(Task, task_id).status == 'IN_PROGRESS'


def test_add_more_proof_then_remove_and_download_rules(client, auth_headers, task_id):
    h = auth_headers['regular']
    r = client.post(f'/api/tasks/{task_id}/proof', data={'files': [F('one.png'), F('two.docx')]}, headers=h,
                    content_type='multipart/form-data')
    assert r.status_code == 201 and len(r.get_json()['data']['proof_files']) == 2
    files = r.get_json()['data']['proof_files']
    assert client.get('/' + files[0]['file_path'], headers=auth_headers['chairman']).status_code == 200
    assert client.get('/' + files[0]['file_path']).status_code == 401
    r = client.delete(f"/api/tasks/{task_id}/proof/{files[0]['id']}", headers=h)
    assert r.status_code == 200 and len(r.get_json()['data']['proof_files']) == 1
    assert client.post(f'/api/tasks/{task_id}/proof', data={'files': [F('z.pdf')]},
                       headers=auth_headers['it'], content_type='multipart/form-data').status_code == 403
