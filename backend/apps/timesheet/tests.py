from django.test import TestCase
from rest_framework.test import APIClient

# Create your tests here.


class TimeEntryQueryCountTests(TestCase):
    """
    Regressione N+1: la lista time entry e il report devono usare un numero
    di query costante, indipendente dal numero di righe. Con molte entry e
    Neon in un'altra regione, l'N+1 superava il timeout di gunicorn (500).
    """

    def setUp(self):
        from datetime import timedelta
        from decimal import Decimal

        from django.contrib.auth import get_user_model
        from django.utils import timezone

        from apps.clients.models import Client
        from apps.projects.models import Project
        from apps.timesheet.models import TimeEntry, UserProjectRate

        self.user = get_user_model().objects.create_user("qc", "qc@example.com", "pw")
        client = Client.objects.create(name="Cliente")
        rated = Project.objects.create(
            name="Con tariffa utente", client=client, default_hourly_rate=Decimal("40")
        )
        plain = Project.objects.create(
            name="Tariffa progetto", client=client, default_hourly_rate=Decimal("40")
        )
        UserProjectRate.objects.create(user=self.user, project=rated, hourly_rate=Decimal("55"))

        now = timezone.now()
        for i in range(30):
            TimeEntry.objects.create(
                user=self.user,
                project=rated if i % 2 else plain,
                start_time=now - timedelta(hours=i + 2),
                end_time=now - timedelta(hours=i + 1),
            )
        self.today = now.date()
        self.api = APIClient()
        self.api.force_authenticate(self.user)

    def test_time_entries_list_constant_queries(self):
        with self.assertNumQueries(1):
            response = self.api.get("/api/v1/time-entries/")
        self.assertEqual(response.status_code, 200)
        # La tariffa utente (55) ha ancora la precedenza su quella di progetto (40).
        rates = {entry["resolved_hourly_rate"] for entry in response.json()}
        self.assertEqual(rates, {40.0, 55.0})

    def test_report_summary_constant_queries(self):
        with self.assertNumQueries(1):
            response = self.api.get(
                "/api/v1/reports/summary/",
                {"start_after": "2000-01-01",
                 "start_before": self.today.isoformat()},
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["totals"]["entries_count"], 30)
