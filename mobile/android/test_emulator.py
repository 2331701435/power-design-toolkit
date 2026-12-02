"""Local Android verification harness for isolated build agents.

Starts a dedicated emulator and keeps adb in the same process/network namespace.
The operator places JSON commands in evidence/android-commands; results are written
beside the commands. This is a developer test tool, never packaged in the APK.
"""
from __future__ import annotations
import argparse
import json
import os
from pathlib import Path
import subprocess
import time
import urllib.request

APP_ID = 'io.github.user2331701435.powerdesign'

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--tools',type=Path,required=True)
    parser.add_argument('--evidence',type=Path,required=True)
    parser.add_argument('--minutes',type=int,default=40)
    args=parser.parse_args()
    tools=args.tools.resolve(); evidence=args.evidence.resolve();evidence.mkdir(parents=True,exist_ok=True)
    commands=evidence/'android-commands'; commands.mkdir(exist_ok=True)
    env=os.environ.copy(); env.update(ANDROID_HOME=str(tools/'android-sdk'),ANDROID_AVD_HOME=str(tools/'avd'),ANDROID_USER_HOME=str(tools/'android-user'),ANDROID_ADB_SERVER_PORT='5038',TMPDIR=str(tools/'tmp'),ANDROID_I_WANT_MY_TCG='yes')
    sdk=tools/'android-sdk'; adb=str(sdk/'platform-tools/adb')
    emulator=[str(sdk/'emulator/emulator'),'-avd','PowerDesignOffline35','-no-window','-no-audio','-no-boot-anim','-no-snapshot','-no-metrics','-accel','off','-gpu','swiftshader','-memory','2048','-cores','2','-port','5556','-camera-back','none','-camera-front','none']
    def run(*items,timeout=40,binary=False):
        result=subprocess.run([adb,'-P','5038',*items],env=env,capture_output=True,timeout=timeout)
        if result.returncode: raise RuntimeError(result.stderr.decode(errors='replace') or result.stdout.decode(errors='replace'))
        return result.stdout if binary else result.stdout.decode(errors='replace').strip()
    def device(*items,**kwargs): return run('-s','emulator-5556',*items,**kwargs)
    def cdp(expression):
        from websockets.sync.client import connect
        pid=device('shell','pidof',APP_ID).split()[0]
        device('forward','tcp:9223',f'localabstract:webview_devtools_remote_{pid}')
        opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open('http://127.0.0.1:9223/json/list',timeout=20) as response:
            pages=json.load(response)
        page=next(x for x in pages if x.get('type')=='page')
        with connect(page['webSocketDebuggerUrl'],proxy=None,open_timeout=30,max_size=16*1024*1024) as ws:
            ws.send(json.dumps({'id':1,'method':'Runtime.evaluate','params':{'expression':expression,'returnByValue':True,'awaitPromise':True}}))
            while True:
                message=json.loads(ws.recv(timeout=180))
                if message.get('id')==1:return message
    started=time.time(); booted=False; last_status=0
    with (evidence/'emulator-console.log').open('w') as log:
        process=subprocess.Popen(emulator,env=env,stdout=log,stderr=subprocess.STDOUT)
        try:
            run('start-server')
            while time.time()-started < args.minutes*60:
                if process.poll() is not None: raise RuntimeError(f'emulator exited {process.returncode}')
                now=time.time()
                if now-last_status>20:
                    try:
                        devices=run('devices','-l')
                        if 'emulator-5556' not in devices:
                            run('connect','127.0.0.1:5557')
                            devices=run('devices','-l')
                        if any(line.split()[:2] == ['emulator-5556', 'device'] for line in devices.splitlines()):
                            booted=device('shell','getprop','sys.boot_completed',timeout=10)=='1'
                        status={'elapsed_s':round(now-started),'booted':booted,'devices':devices}
                        if not booted and any(line.split()[:2] == ['emulator-5556', 'device'] for line in devices.splitlines()):
                            status['boot_animation']=device('shell','getprop','init.svc.bootanim',timeout=10)
                            status['zygote']=device('shell','getprop','init.svc.zygote',timeout=10)
                            (evidence/'emulator-boot-logcat.txt').write_text(device('logcat','-d','-t','200',timeout=20))
                    except Exception as error: status={'elapsed_s':round(now-started),'booted':booted,'error':str(error)}
                    (evidence/'emulator-status.json').write_text(json.dumps(status,ensure_ascii=False,indent=2))
                    last_status=now
                for path in sorted(commands.glob('*.request.json')):
                    response_path=path.with_name(path.name.replace('.request.json','.response.json'))
                    if response_path.exists():continue
                    request=json.loads(path.read_text());action=request['action']
                    try:
                        if action=='stop':
                            response_path.write_text(json.dumps({'ok':True,'result':'stopping'}));return
                        if not booted and action != 'adb':continue
                        if action=='install': result=device('install','-r',str(Path(request['path']).resolve()),timeout=300)
                        elif action=='launch':
                            device('shell','am','force-stop',APP_ID)
                            result=device('shell','am','start','-n',APP_ID+'/.MainActivity')
                        elif action=='screenshot':
                            target=evidence/(request.get('name','android-screen')+'.png');target.write_bytes(device('exec-out','screencap','-p',binary=True));result=str(target)
                        elif action=='ui':
                            device('shell','uiautomator','dump','/sdcard/pdt-window.xml',timeout=90)
                            result=device('exec-out','cat','/sdcard/pdt-window.xml')
                        elif action=='adb':result=device(*request['args'],timeout=request.get('timeout',60))
                        elif action=='cdp':result=cdp(request['expression'])
                        else:raise ValueError('Unknown test action: '+action)
                        response={'ok':True,'result':result}
                    except Exception as error:response={'ok':False,'error':str(error)}
                    response_path.write_text(json.dumps(response,ensure_ascii=False,indent=2))
                time.sleep(2)
        finally:
            process.terminate()
            try:process.wait(timeout=20)
            except subprocess.TimeoutExpired:process.kill()
            run('kill-server')

if __name__=='__main__':main()
