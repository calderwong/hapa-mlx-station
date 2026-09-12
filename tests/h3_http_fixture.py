"""Explicit fixture-only HTTP harness; never installed as a production backend."""
from contextlib import asynccontextmanager
import os
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from fastapi import FastAPI
import uvicorn
from hapa_media_node.config import load_settings
from hapa_media_node.h3.api import install_routes
from hapa_media_node.h3.backends import BackendRegistry
from hapa_media_node.h3.service import H3Service
from h3_fixtures import FixtureBackend


@asynccontextmanager
async def lifespan(app):
    settings=load_settings()
    settings.token_file.parent.mkdir(parents=True,exist_ok=True)
    settings.token_file.write_text(settings.token)
    settings.token_file.chmod(0o600)
    app.state.h3=H3Service(settings,BackendRegistry([FixtureBackend()]))
    app.state.h3.start()
    try:yield
    finally:app.state.h3.close()


if __name__=='__main__':
    assert os.environ.get('HAPA_H3_FIXTURE')=='explicit-http-proof'
    app=FastAPI(lifespan=lifespan)
    install_routes(app)
    uvicorn.run(app,host='127.0.0.1',port=int(os.environ['HAPA_MEDIA_NODE_PORT']),workers=1)
