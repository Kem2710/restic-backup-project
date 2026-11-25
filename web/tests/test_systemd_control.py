"""Systemd giả có trạng thái trong /tmp, không cài/bật/tắt unit thật."""

import json
import shlex

import pytest
from conftest import ORIGIN, login
from fastapi.testclient import TestClient
from test_jobs import headers, real_demo, worker_process  # noqa: F401
from test_management import terminal, wait_job

from app.main import create_app
from app.services.jobs import configuration
from app.settings import PROJECT_ROOT

MOCK = r"""#!/usr/bin/python3
import os,sys,json,shlex,subprocess
from pathlib import Path
root=Path(os.environ['MOCK_SYSTEMD_ROOT'])
file=root/'state.json'
state=json.loads(file.read_text())
name=Path(sys.argv[0]).name
args=sys.argv[1:]
dir=Path(os.environ['XDG_CONFIG_HOME'])/'systemd/user'
service=dir/'backupctl.service';timer=dir/'backupctl.timer'
def save():file.write_text(json.dumps(state))
def calendar():
    if not timer.exists():return ''
    return next((line.split('=',1)[1] for line in timer.read_text().splitlines()
                 if line.startswith('OnCalendar=')),'')
if name=='systemd-analyze':
    if 'unit-paths' in args:print(dir);raise SystemExit(0)
    if state.get('bad_calendar') and 'calendar' in args:raise SystemExit(1)
    os.execv('/usr/bin/systemd-analyze',['/usr/bin/systemd-analyze',*args])
if name=='busctl':
    if state.get('bus_offline'):raise SystemExit(1)
    prop=args[-1]
    if prop=='ExecStart':
        line=next(line[10:] for line in service.read_text().splitlines()
                  if line.startswith('ExecStart='))
        argv=[value.replace('%%','%').replace('$$','$') for value in shlex.split(line)]
        if state.get('effective_other'):argv[-2]='/other/config.json'
        output={'type':'a(sasbttttuii)','data':[[argv[0],argv,False,0,0,0,0,0,0,0]]}
    elif prop=='Environment':output={'type':'as','data':['PATH=/usr/local/bin:/usr/bin:/bin']}
    elif prop=='EnvironmentFiles':
        output={'type':'a(sb)','data':[['/not-read',False]]
                if state.get('environment_file') else []}
    elif prop=='RandomizedDelayUSec':output={'type':'t','data':300000000}
    elif prop=='AccuracyUSec':output={'type':'t','data':60000000}
    elif prop=='Persistent':output={'type':'b','data':True}
    else:raise SystemExit(1)
    print(json.dumps(output));raise SystemExit(0)
if name=='mv':
    if state.get('fail_second_mv') and args[-1].endswith('backupctl.timer'):
        state['fail_second_mv']=False;save();raise SystemExit(73)
    os.execv('/usr/bin/mv',['/usr/bin/mv',*args])
if name!='systemctl':raise SystemExit(1)
args=[x for x in args if x!='--user']
command=args[0]
if command=='show-environment':raise SystemExit(1 if state.get('bus_offline') else 0)
if command=='show':
    unit=args[-1];p=timer if unit.endswith('.timer') else service
    exists=p.exists();is_timer=unit.endswith('.timer')
    props={'Id':unit,'LoadState':'loaded' if exists else 'not-found',
           'FragmentPath':str(p) if exists else '',
           'DropInPaths':str(dir/(unit+'.d/override.conf')) if state.get('loaded_override') else '',
           'ActiveState':'active' if exists and is_timer and state.get('active') else 'inactive',
           'SubState':'waiting' if exists and is_timer and state.get('active') else 'dead',
           'UnitFileState':('enabled' if state.get('enabled') else 'disabled') if exists else '',
           'ExecStartPre':'','ExecStartPost':'','ExecStop':'','ExecStopPost':'','ExecCondition':''}
    if is_timer:
        props.update(Unit='other.service' if state.get('wrong_trigger') else 'backupctl.service',
                     Triggers='backupctl.service',
                     TimersCalendar='{ OnCalendar='+calendar()+' ; next_elapse=ignored; }')
    print('\n'.join(key+'='+value for key,value in props.items()));raise SystemExit(0)
state.setdefault('calls',[]).append(args)
if command=='daemon-reload':
    if state.get('fail_reload',0)>0:state['fail_reload']-=1;save();raise SystemExit(1)
elif command=='enable':
    state['enabled']=True
    if '--now' in args:
        if state.get('fail_start_once'):state['fail_start_once']=False;save();raise SystemExit(1)
        state['active']=True
elif command=='disable':
    state['enabled']=False
    state['active']=False if '--now' in args else state.get('active',False)
elif command in {'start','restart'}:
    if state.get('fail_start_always'):save();raise SystemExit(1)
    state['active']=True
elif command=='stop':state['active']=False
else:raise SystemExit(1)
save()
"""


@pytest.fixture
def unit_demo(real_demo):  # noqa: F811
    settings, database, cli, source, password = real_demo
    root = source.parent / "systemd-mock"
    root.mkdir()
    bin_dir = root / "bin"
    bin_dir.mkdir()
    state = root / "state.json"
    state.write_text(json.dumps({"enabled": False, "active": False, "calls": []}))
    for name in ("systemctl", "busctl", "systemd-analyze", "mv"):
        path = bin_dir / name
        path.write_text(MOCK)
        path.chmod(0o700)
    wrapper = root / "cli-wrapper.sh"
    wrapper.write_text(
        "#!/usr/bin/bash\nexport PATH="
        + shlex.quote(str(bin_dir) + ":/usr/local/bin:/usr/bin:/bin")
        + "\nexport MOCK_SYSTEMD_ROOT="
        + shlex.quote(str(root))
        + "\nexec /usr/bin/bash "
        + shlex.quote(str(PROJECT_ROOT / "backupctl.sh"))
        + ' "$@"\n'
    )
    wrapper.chmod(0o700)
    selected = settings.model_copy(update={"cli_path": wrapper, "allow_schedule_control": True})
    selected.account_home.mkdir(parents=True, exist_ok=True)
    with TestClient(create_app(selected), base_url=ORIGIN) as client:
        login(client)
        yield selected, database, client, state


def scope(client):
    response = client.get("/api/schedule/scope")
    assert response.status_code == 200, response.text
    return response.json()


def schedule(client, settings, action, hour=None, minute=None):
    current = scope(client)
    return client.post(
        "/api/schedule/actions",
        json={
            "confirmation_fingerprint": configuration(settings)["fingerprint"],
            "unit_fingerprint": current["unit_fingerprint"],
            "action": action,
            "hour": hour,
            "minute": minute,
        },
        headers=headers(client),
    )


def mutate(path, **values):
    data = json.loads(path.read_text())
    data.update(values)
    path.write_text(json.dumps(data))


@pytest.mark.integration
def test_scope_install_update_enable_disable_jobs_mock(unit_demo):
    settings, database, client, state = unit_demo
    assert scope(client)["state"] == "absent"
    preview = client.post(
        "/api/schedule/preview",
        json={
            "confirmation_fingerprint": configuration(settings)["fingerprint"],
            "hour": 3,
            "minute": 17,
        },
        headers=headers(client),
    )
    assert preview.status_code == 200 and preview.json()["calendar"] == "*-*-* 03:17:00"
    assert preview.json()["next_expected"] and preview.json()["timezone"]
    with worker_process(settings, database):
        installed = wait_job(database, schedule(client, settings, "install", 3, 17))
        assert installed.operation == "schedule_install"
        current = scope(client)
        assert (
            current["state"] == "matched"
            and not current["timer_active"]
            and not current["timer_enabled"]
        )
        wait_job(database, schedule(client, settings, "enable"))
        assert scope(client)["timer_active"] and scope(client)["timer_enabled"]
        wait_job(database, schedule(client, settings, "update", 4, 23))
        assert scope(client)["calendar"] == "*-*-* 04:23:00"
        wait_job(database, schedule(client, settings, "disable"))
        assert not scope(client)["timer_active"] and not scope(client)["timer_enabled"]
    commands = json.loads(state.read_text())["calls"]
    assert ["enable", "--now", "backupctl.timer"] in commands
    assert not any("backupctl.service" in command for command in commands)


@pytest.mark.integration
@pytest.mark.parametrize(
    "problem",
    [
        "foreign",
        "loaded_override",
        "latent_override",
        "effective_other",
        "environment_file",
        "wrong_trigger",
        "bus_offline",
    ],
)
def test_unverified_scope_never_controls(unit_demo, problem):
    settings, database, client, state = unit_demo
    with worker_process(settings, database):
        wait_job(database, schedule(client, settings, "install", 2, 0))
    unit_dir = settings.account_home / ".config/systemd/user"
    if problem == "foreign":
        file = unit_dir / "backupctl.service"
        file.write_text(file.read_text().replace(str(settings.backup_config), "/other/config.json"))
    elif problem == "latent_override":
        directory = unit_dir / "backupctl.timer.d"
        directory.mkdir()
        (directory / "override.conf").write_text("[Timer]\nUnit=other.service\n")
    else:
        mutate(state, **{problem: True})
    old_calls = json.loads(state.read_text())["calls"]
    current = scope(client)
    assert current["state"] in {"unverified", "unreachable"}
    response = client.post(
        "/api/schedule/actions",
        json={
            "action": "disable",
            "confirmation_fingerprint": configuration(settings)["fingerprint"],
            "unit_fingerprint": current["unit_fingerprint"] or "a" * 64,
        },
        headers=headers(client),
    )
    assert response.status_code == 409
    assert json.loads(state.read_text())["calls"] == old_calls


@pytest.mark.integration
@pytest.mark.parametrize("fault", ["fail_second_mv", "fail_reload"])
def test_install_failure_rolls_back_without_fake_success(unit_demo, fault):
    from test_jobs import until

    settings, database, client, state = unit_demo
    mutate(state, **{fault: 1})
    with worker_process(settings, database):
        response = schedule(client, settings, "install", 5, 11)
        assert response.status_code == 202, response.text
        job = until(lambda: terminal(database, response.json()["id"]))
        assert job.state == "failed" and job.cli_exit_code != 0
        assert scope(client)["state"] == "absent"
        assert json.loads(job.summary_json)["rollback"] == "complete"


@pytest.mark.integration
def test_partial_enable_restores_initial_state(unit_demo):
    from test_jobs import until

    settings, database, client, state = unit_demo
    with worker_process(settings, database):
        wait_job(database, schedule(client, settings, "install", 2, 0))
        mutate(state, fail_start_once=True)
        response = schedule(client, settings, "enable")
        job = until(lambda: terminal(database, response.json()["id"]))
        assert job.state == "failed" and json.loads(job.summary_json)["rollback"] == "complete"
        current = scope(client)
        assert not current["timer_active"] and not current["timer_enabled"]


@pytest.mark.integration
def test_calendar_invalid_and_changed_unit_after_enqueue(unit_demo):
    from test_jobs import advertised, until

    settings, database, client, state = unit_demo
    original = json.loads(state.read_text())["calls"]
    for changes in ({"hour": 24}, {"minute": 60}, {"hour": True}, {"calendar": "*-*-* *:*:*"}):
        response = client.post(
            "/api/schedule/preview",
            json={
                "confirmation_fingerprint": configuration(settings)["fingerprint"],
                "hour": 2,
                "minute": 0,
                **changes,
            },
            headers=headers(client),
        )
        assert response.status_code == 422
    mutate(state, bad_calendar=True)
    response = client.post(
        "/api/schedule/preview",
        json={
            "confirmation_fingerprint": configuration(settings)["fingerprint"],
            "hour": 2,
            "minute": 0,
        },
        headers=headers(client),
    )
    assert response.status_code == 422
    assert json.loads(state.read_text())["calls"] == original
    mutate(state, bad_calendar=False)
    with worker_process(settings, database):
        wait_job(database, schedule(client, settings, "install", 2, 0))
    with advertised(database, settings):
        response = schedule(client, settings, "update", 3, 0)
        assert response.status_code == 202
    file = settings.account_home / ".config/systemd/user/backupctl.service"
    file.write_text(file.read_text() + "# external change\n")
    changed = file.read_bytes()
    original_calls = json.loads(state.read_text())["calls"]
    with worker_process(settings, database):
        job = until(lambda: terminal(database, response.json()["id"]))
        assert job.state == "failed" and job.cli_exit_code == 76
    assert file.read_bytes() == changed
    assert json.loads(state.read_text())["calls"] == original_calls


@pytest.mark.integration
def test_unverified_rollback_requires_review(unit_demo):
    from test_jobs import until

    from app.services.jobs import capabilities

    settings, database, client, state = unit_demo
    with worker_process(settings, database):
        wait_job(database, schedule(client, settings, "install", 2, 0))
        wait_job(database, schedule(client, settings, "enable"))
        mutate(state, fail_start_always=True)
        response = schedule(client, settings, "update", 3, 0)
        job = until(lambda: terminal(database, response.json()["id"]))
        assert job.state == "interrupted" and job.reviewed_at is None
        assert json.loads(job.summary_json)["rollback"] == "unverified"
        until(lambda: capabilities(database, settings)["blocked"])
