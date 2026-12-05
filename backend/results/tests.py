"""Automated tests for the Result Publishing API.

They run in the CI pipeline against real PostgreSQL and Redis containers,
so they test the same things the app does in production:
health check, teacher-only CSV upload, and the Redis cache.
"""
from django.contrib.auth.models import User
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from .models import Result
from .views import cache_key

UPLOAD_URL = "/api/results/upload/"

SAMPLE_CSV = (
    "student_id,student_name,subject,marks,grade\n"
    "STU001,Alice Rahman,Mathematics,92,A+\n"
    "STU001,Alice Rahman,Physics,85,A\n"
    "STU002,Bob Karim,Mathematics,74,B\n"
)


def csv_file(text, name="results.csv"):
    return SimpleUploadedFile(name, text.encode("utf-8"), content_type="text/csv")


class HealthTests(TestCase):
    def test_health_reports_database_and_redis_ok(self):
        response = APIClient().get("/api/health/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(), {"status": "ok", "database": "ok", "redis": "ok"}
        )


class UploadTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.teacher = User.objects.create_user("teacher", password="test-only-password")

    def login_as_teacher(self):
        token = Token.objects.create(user=self.teacher)
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {token.key}")

    def upload(self, text, name="results.csv"):
        return self.client.post(UPLOAD_URL, {"file": csv_file(text, name)}, format="multipart")

    def test_upload_requires_login(self):
        response = self.upload(SAMPLE_CSV)
        self.assertEqual(response.status_code, 401)
        self.assertEqual(Result.objects.count(), 0)

    def test_teacher_can_upload_csv(self):
        self.login_as_teacher()
        response = self.upload(SAMPLE_CSV)
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["created"], 3)
        self.assertEqual(response.json()["students_affected"], 2)
        self.assertEqual(Result.objects.count(), 3)

    def test_reupload_updates_rows_instead_of_duplicating(self):
        self.login_as_teacher()
        self.upload(SAMPLE_CSV)
        response = self.upload(SAMPLE_CSV)
        self.assertEqual(response.json()["created"], 0)
        self.assertEqual(response.json()["updated"], 3)
        self.assertEqual(Result.objects.count(), 3)

    def test_rejects_csv_with_missing_columns(self):
        self.login_as_teacher()
        response = self.upload("student_id,subject\nSTU001,Mathematics\n")
        self.assertEqual(response.status_code, 400)
        self.assertIn("Missing column", response.json()["detail"])

    def test_rejects_non_csv_file(self):
        self.login_as_teacher()
        response = self.upload(SAMPLE_CSV, name="results.txt")
        self.assertEqual(response.status_code, 400)


class LookupAndCacheTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
        Result.objects.create(
            student_id="STU001", student_name="Alice Rahman",
            subject="Mathematics", marks=92, grade="A+",
        )
        Result.objects.create(
            student_id="STU001", student_name="Alice Rahman",
            subject="Physics", marks=85, grade="A",
        )

    def test_first_lookup_from_database_second_from_cache(self):
        first = self.client.get("/api/results/STU001/")
        second = self.client.get("/api/results/STU001/")
        self.assertEqual(first.status_code, 200)
        self.assertEqual(first.json()["source"], "database")
        self.assertEqual(second.json()["source"], "cache")
        self.assertEqual(first.json()["total_marks"], "177.00")
        self.assertEqual(first.json()["average"], "88.50")

    def test_unknown_student_returns_404(self):
        response = self.client.get("/api/results/STU999/")
        self.assertEqual(response.status_code, 404)

    def test_upload_clears_the_cached_result(self):
        self.client.get("/api/results/STU001/")
        self.assertIsNotNone(cache.get(cache_key("STU001")))

        teacher = User.objects.create_user("teacher", password="test-only-password")
        token = Token.objects.create(user=teacher)
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {token.key}")
        new_marks = "student_id,student_name,subject,marks,grade\nSTU001,Alice Rahman,Physics,95,A+\n"
        self.client.post(UPLOAD_URL, {"file": csv_file(new_marks)}, format="multipart")

        self.assertIsNone(cache.get(cache_key("STU001")))
        response = self.client.get("/api/results/STU001/")
        self.assertEqual(response.json()["source"], "database")
        self.assertEqual(response.json()["total_marks"], "187.00")
