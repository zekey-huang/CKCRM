import re
import unittest
from unittest.mock import patch

from app import create_app
from app.services.transformers import STAGES

SAMPLE_CLIENTS = [
    {"name": "Al", "email": "al@example.com", "phone": "5165550001", "car_model": "Civic",
     "service": "Detailing", "stage": "Contacted", "source": "Typeform",
     "submitted_at": "2025-07-01 09:00:00"},
    {"name": "Bo", "email": "bo@example.com", "phone": "5165550002", "car_model": "M3",
     "service": "Ceramic Coating", "stage": "New Lead", "source": "Typeform",
     "submitted_at": "2025-07-02 09:00:00"},
    {"name": "Cy", "email": "cy@example.com", "phone": "5165550003", "car_model": "Model 3",
     "service": "Detailing", "stage": "Followed Up", "source": "Typeform",
     "submitted_at": "2025-07-03 09:00:00"},
]


def sort_links(html):
    return set(re.findall(r'href="(\?sort=[^"]+)"', html))


@patch("app.routes.dashboard.load_clients", return_value=SAMPLE_CLIENTS)
class TestDashboardRoute(unittest.TestCase):
    def setUp(self):
        self.client = create_app().test_client()

    def test_sort_link_toggles_to_desc(self, _):
        """ After sorting a column ascending, its header should link to descending """
        html = self.client.get("/?sort=name&order=asc").data.decode()
        self.assertIn("?sort=name&order=desc", sort_links(html))

    def test_sort_links_keep_grouped_view(self, _):
        """ Sort links in the grouped view should keep group_by=stage """
        html = self.client.get("/?group_by=stage").data.decode()
        links = sort_links(html)
        self.assertTrue(links)
        self.assertTrue(all("group_by=stage" in link for link in links))

    def test_grouped_view_stage_order(self, _):
        """ Stage tables should render in pipeline order """
        html = self.client.get("/?group_by=stage").data.decode()
        headers = re.findall(r'stage-header">([^<]*)<', html)
        self.assertEqual(headers, ["New Lead", "Contacted", "Followed Up"])

    def test_form_offers_every_stage(self, _):
        html = self.client.get("/").data.decode()
        options = re.findall(r'<option value="([^"]+)">', html)
        self.assertEqual(options, STAGES)


if __name__ == "__main__":
    unittest.main()
