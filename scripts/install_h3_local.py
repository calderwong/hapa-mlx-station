#!/usr/bin/env python3
"""Install an already-reviewed H3 station and backend into a local user runtime.

No source mutation or network downloads. Refuses an existing unrelated hapa CLI,
an occupied destination, or incomplete model verification. Prints the exact
launchctl action for the caller; launching is an explicit separate step.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import plistlib
import shutil
import sys


def quote(value):
    return "'" + str(value).replace("'", "'\"'\"'") + "'"


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--station',type=Path,required=True)
    parser.add_argument('--runtime',type=Path,required=True)
    parser.add_argument('--backend-build',type=Path,required=True)
    parser.add_argument('--backend-revision',required=True)
    parser.add_argument('--destination',type=Path,default=Path.home()/'.hapa/media/h3')
    args=parser.parse_args()
    station=args.station.expanduser().resolve()
    source=args.runtime.expanduser().resolve()
    dest=args.destination.expanduser().resolve()
    binary=args.backend_build.resolve()/'apps/vpipe/vpipe'
    library=args.backend_build.resolve()/'libvpipe.dylib'
    python=station/'.venv/bin/python'
    for path in (binary,library,python,station/'bin/hapa'):
        if not path.is_file():raise RuntimeError(f'Missing installation input: {path}')
    manifest=json.loads((source/'vpipe/hapa-models.json').read_text())
    if not all(manifest.get(key,{}).get('verified') for key in ('fl2va','ref2va')):
        raise RuntimeError('Both model partitions must be verified before installation')
    wrapper=Path.home()/'.local/bin/hapa'
    if wrapper.exists() and 'HAPA H3 managed entrance' not in wrapper.read_text():
        raise RuntimeError('An unrelated hapa CLI already exists; integrate it explicitly')
    plist=Path.home()/'Library/LaunchAgents/ai.hapa.media.h3.plist'
    if plist.exists():raise RuntimeError('LaunchAgent already exists; inspect before replacing')
    if dest.exists():raise RuntimeError('Destination already exists; inspect before updating')
    dest.parent.mkdir(parents=True,exist_ok=True)
    if source.stat().st_dev != dest.parent.stat().st_dev:
        raise RuntimeError('Runtime move would cross filesystems; choose an explicit storage plan')
    # Reserve the models atomically, retaining all preparation receipts/logs.
    os.rename(source,dest)
    (dest/'backend/bin').mkdir(parents=True,exist_ok=True)
    (dest/'backend/lib').mkdir(parents=True,exist_ok=True)
    shutil.copy2(binary,dest/'backend/bin/vpipe')
    shutil.copy2(library,dest/'backend/lib/libvpipe.0.dylib')
    shutil.copy2(args.backend_build.resolve().parent/'LICENSE',dest/'backend/LICENSE')
    wrapper.parent.mkdir(parents=True,exist_ok=True)
    wrapper.write_text('#!/bin/sh\n# HAPA H3 managed entrance\nexec '+quote(python)+' '+quote(station/'bin/hapa')+' "$@"\n')
    wrapper.chmod(0o755)
    env={'HAPA_H3_VPIPE_WORKSPACE':str(dest/'vpipe'),'HAPA_H3_VPIPE_BIN':str(dest/'backend/bin/vpipe'),
         'HAPA_H3_VPIPE_REVISION':args.backend_revision,'HAPA_MEDIA_NODE_STORAGE_DIR':str(station/'data'),
         'HAPA_MEDIA_NODE_TOKEN_FILE':str(station/'.node_token'),
         'PATH':'/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin'}
    launch={'Label':'ai.hapa.media.h3','ProgramArguments':[str(python),'-m','hapa_media_node.h3','serve','--port','8723'],
            'WorkingDirectory':str(station),'EnvironmentVariables':env,'RunAtLoad':True,
            'KeepAlive':{'SuccessfulExit':False},'ThrottleInterval':30,
            'StandardOutPath':str(dest/'service.stdout.log'),'StandardErrorPath':str(dest/'service.stderr.log')}
    plist.parent.mkdir(parents=True,exist_ok=True)
    plist.write_bytes(plistlib.dumps(launch));plist.chmod(0o600)
    (dest/'installation.json').write_text(json.dumps({'station':str(station),'runtime':str(dest),'cli':str(wrapper),
        'launch_agent':str(plist),'backend_revision':args.backend_revision,'environment':env},indent=2))
    print(json.dumps({'ok':True,'runtime':str(dest),'cli':str(wrapper),'launch_agent':str(plist),
                     'pending':'Set the backend loader rpath, verify --version/--gpu-info, then launchctl bootstrap'},indent=2))


if __name__=='__main__':main()
