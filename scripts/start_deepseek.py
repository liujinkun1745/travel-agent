"""Local DeepSeek preview. Reads data-only private JSON; never starts a mock model."""
import argparse
import json
import os
from pathlib import Path
import secrets
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
BASE_URL = 'https://api.deepseek.com/v1'


def validate_settings(raw):
    key = str(raw.get('apiKey') or '').strip()
    if not key or key in {'local-mock-only', 'YOUR_API_KEY'}:
        raise ValueError('请先在 deepseek.local.json 的 apiKey 字段填写真实 DeepSeek 密钥；不要发到聊天。')
    return {'apiKey': key, 'model': str(raw.get('model') or 'deepseek-flash').strip(),
            'baiduMapAk': str(raw.get('baiduMapAk') or '').strip()}


def amap_settings(root):
    path = root / 'amap.local.json'
    fields = {'webServiceKey': 'AMAP_WEB_SERVICE_KEY', 'jsKey': 'AMAP_JS_KEY',
              'securityJsCode': 'AMAP_SECURITY_JS_CODE'}
    try:
        values = json.loads(path.read_text(encoding='utf-8-sig')) if path.is_file() else {}
        if not isinstance(values, dict):
            raise ValueError()
        config = {name: (values.get(field) or os.environ.get(name, '')).strip()
                  for field, name in fields.items()}
    except (ValueError, AttributeError, OSError):
        raise ValueError('请检查 amap.local.json 的 JSON 格式，密钥应放在双引号内。') from None
    if any(config.values()):
        if not config['AMAP_WEB_SERVICE_KEY']:
            raise ValueError('请填写高德 Web 服务 webServiceKey。')
        if bool(config['AMAP_JS_KEY']) != bool(config['AMAP_SECURITY_JS_CODE']):
            raise ValueError('地图展示需要同时填写 jsKey 和 securityJsCode，也可以同时留空。')
        if any(v and (not v.isascii() or not v.isalnum()) for v in config.values()):
            raise ValueError('高德密钥格式有误，请检查是否多复制了空格或其他内容。')
        if config['AMAP_JS_KEY'] and len(set(config.values())) < 3:
            raise ValueError('请分别填写两个平台的 Key 和 JS 安全密钥，三者不能相同。')
    return config


def child_environment(env, name):
    child = env.copy()
    if name != 'agent':
        for key in ('DEEPSEEK_API_KEY', 'BAIDU_MAP_AK', 'AMAP_WEB_SERVICE_KEY'):
            child.pop(key, None)
    if name != 'java':
        child.pop('JWT_SECRET', None)
    if name == 'frontend':
        child.pop('AGENT_INTERNAL_TOKEN', None)
        child['TRAVEL_AMAP_ENABLED'] = '1' if env.get('AMAP_WEB_SERVICE_KEY') and env.get('TRAVEL_MAP_PROVIDER') != 'off' else '0'
    else:
        child.pop('AMAP_JS_KEY', None)
        child.pop('AMAP_SECURITY_JS_CODE', None)
    return child


def build_environment(root, settings):
    env = dict(os.environ)
    temp = root / '.cache' / 'deepseek-preview' / 'tmp'
    env.update(DEEPSEEK_API_KEY=settings['apiKey'], AGENT_MODEL=settings['model'],
               AGENT_BASE_URL=BASE_URL, AGENT_SERVICE_URL='http://127.0.0.1:15000',
               AGENT_INTERNAL_TOKEN=secrets.token_hex(32), JWT_SECRET=secrets.token_hex(32),
               AGENT_RAG_ENABLED='false', SSLKEYLOGFILE='', TEMP=str(temp), TMP=str(temp),
               PYTHONDONTWRITEBYTECODE='1', PYTHONNOUSERSITE='1')
    env.pop('SILICONFLOW_API_KEY', None)
    if settings.get('baiduMapAk'):
        env['BAIDU_MAP_AK'] = settings['baiduMapAk']
    env.pop('PYTHONPATH', None)
    return env


def agent_ready(python, cwd, env):
    try:
        result = subprocess.run(
            [python, '-B', '-c', 'import uvicorn, openai; from server import app'],
            cwd=cwd, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            timeout=25, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        return result.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def wait_local(url, children, expected=200):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        if any(child.poll() is not None for child in children):
            raise RuntimeError('服务启动退出，请检查 .cache/deepseek-preview 的日志。')
        try:
            with opener.open(url, timeout=2) as response:
                if response.status == expected:
                    return
        except urllib.error.HTTPError as error:
            if error.code == expected:
                return
        except (OSError, urllib.error.URLError):
            pass
        time.sleep(.25)
    raise RuntimeError('本地服务启动超时，请检查 .cache/deepseek-preview 的日志。')


def preview_database(persist):
    if persist:
        return ['--spring.datasource.url=jdbc:h2:file:./travel-server-java/data/preview/traveldb;MODE=MySQL',
                '--spring.jpa.hibernate.ddl-auto=update']
    return ['--spring.datasource.url=jdbc:h2:mem:deepseekpreview;DB_CLOSE_DELAY=-1',
            '--spring.jpa.hibernate.ddl-auto=create-drop']


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true', help='仅检查本地配置，不启动服务、不调用 API')
    parser.add_argument('--persist', action='store_true', help='将预览账号、聊天和行程保存到独立的 H2 文件')
    args = parser.parse_args(argv)
    config = ROOT / 'deepseek.local.json'
    try:
        settings = validate_settings(json.loads(config.read_text(encoding='utf-8-sig')))
    except (OSError, ValueError, TypeError):
        print('请先在项目根目录 deepseek.local.json 的 apiKey 字段填写真实 DeepSeek 密钥。', file=sys.stderr)
        return 2
    try:
        amap = amap_settings(ROOT)
    except ValueError as error:
        print(str(error), file=sys.stderr)
        return 2
    if args.check:
        status = '路线及地图' if amap['AMAP_JS_KEY'] else '仅路线' if amap['AMAP_WEB_SERVICE_KEY'] else '未启用'
        print(f'本地配置格式通过。高德{status}。尚未联网验证密钥或模型。')
        return 0

    for port in (15000, 15174, 18081):
        with socket.socket() as probe:
            if probe.connect_ex(('127.0.0.1', port)) == 0:
                print(f'端口 {port} 已占用。请先停止旧预览；不会自动终止未知进程。', file=sys.stderr)
                return 2
    cache = ROOT / '.cache' / 'deepseek-preview'
    if args.persist:
        cache = cache / 'persistent'
    (cache / 'tmp').mkdir(parents=True, exist_ok=True)
    env = build_environment(ROOT, settings)
    env.update(amap)
    env['TEMP'] = env['TMP'] = str(cache / 'tmp')
    venv = ROOT / 'travel-agent-py' / '.venv' / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')
    python = str(venv) if venv.is_file() else sys.executable
    if not agent_ready(python, ROOT / 'travel-agent-py', child_environment(env, 'agent')):
        print('无法加载 Python 服务，请按 docs/RUNNING.md 在 travel-agent-py/.venv 安装 requirements.txt。', file=sys.stderr)
        return 2
    jdk21 = Path('C:/Program Files/Java/jdk-21/bin/java.exe')
    java = str(jdk21) if jdk21.is_file() else shutil.which('java')
    node = shutil.which('node')
    jar = ROOT / 'travel-server-java' / 'target' / 'travel-server-java-1.0.0.jar'
    if not java or not node or not jar.is_file():
        print('缺少 Java、Node 或已构建 JAR；请按 docs/RUNNING.md 准备。', file=sys.stderr)
        return 2
    flags = (subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP) if os.name == 'nt' else 0
    children, handles = [], []
    def launch(name, command, cwd):
        out = (cache / f'{name}.log').open('w', encoding='utf-8')
        err = (cache / f'{name}-error.log').open('w', encoding='utf-8')
        handles.extend([out, err])
        child_env = child_environment(env, name)
        child = subprocess.Popen(command, cwd=cwd, env=child_env, stdin=subprocess.DEVNULL,
                                 stdout=out, stderr=err, creationflags=flags)
        children.append(child)
        return child
    try:
        agent = launch('agent', [python, '-B', '-m', 'uvicorn', 'server:app', '--host', '127.0.0.1', '--port', '15000', '--no-access-log'], ROOT / 'travel-agent-py')
        backend = launch('java', [java, f'-Djava.io.tmpdir={env["TEMP"]}', '-jar', str(jar),
            '--server.address=127.0.0.1', '--server.port=18081', *preview_database(args.persist),
            '--spring.profiles.active=demo',
            '--app.cors-origins=http://127.0.0.1:15174'], ROOT)
        frontend = launch('frontend', [node, 'scripts/preview_frontend.mjs'], ROOT)
        wait_local('http://127.0.0.1:15000/health', children)
        wait_local('http://127.0.0.1:18081/api/chat/sessions', children, expected=401)
        wait_local('http://127.0.0.1:15174', children)
        state = dict(Mode='DeepSeek real API; model connectivity not probed', Frontend='http://127.0.0.1:15174',
                     PythonPid=agent.pid, JavaPid=backend.pid, NodePid=frontend.pid)
        (cache / 'processes.json').write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding='utf-8')
        print('已启动真实 DeepSeek 模式：http://127.0.0.1:15174；demo / demo123。')
        print('预览数据保存到 travel-server-java/data/preview。' if args.persist else '内存模式，停止服务后预览数据会清空。')
        print('本启动检查没有调用付费模型；发送聊天/规划将按服务商规则计费。')
        return 0
    except Exception:
        for child in children:
            if child.poll() is None:
                child.terminate()
        print(f'启动失败，已关闭本次启动的子进程。请检查 {cache} 下的日志。', file=sys.stderr)
        return 1
    finally:
        for handle in handles:
            handle.close()


if __name__ == '__main__':
    raise SystemExit(main())
