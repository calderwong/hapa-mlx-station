"""A retiring node must decline work before it enters the queue."""

import unittest
from types import SimpleNamespace

from fastapi import HTTPException

from hapa_media_node.app import ImageGenerationRequest, create_app


class NodeDrainTests(unittest.TestCase):
    def test_retiring_node_rejects_new_job_before_accessing_storage(self):
        app = create_app()
        route = next(r for r in app.routes if r.path == "/v1/images/generations")
        self.assertFalse(app.state.is_draining())
        app.state.is_draining = lambda: True
        with self.assertRaises(HTTPException) as error:
            route.endpoint(ImageGenerationRequest(prompt="drain probe", model="schnell"), SimpleNamespace(app=app))
        self.assertEqual(error.exception.status_code, 503)
        self.assertEqual(error.exception.detail, "Node shutting down")
