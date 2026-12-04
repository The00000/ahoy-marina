import unittest

from app.main import app


class RootRouteTests(unittest.TestCase):
    def test_root_returns_project_hello_message(self):
        route = next(route for route in app.routes if route.path == "/")
        self.assertEqual(route.endpoint(), "ahoy-marina hello")


if __name__ == "__main__":
    unittest.main()
