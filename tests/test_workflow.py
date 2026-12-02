import os
import re
import unittest
from datetime import date, timedelta

os.environ['DATABASE_URL'] = 'sqlite:///:memory:'

from bloodbridge import BloodRequest, Donation, app, db, init_db


class BloodBridgeWorkflowTest(unittest.TestCase):
    def post_form(self, client, path, **fields):
        page = client.get(path)
        self.assertEqual(page.status_code, 200)
        token = re.search(r'name="csrf_token"[^>]+value="([^"]+)"', page.get_data(as_text=True))
        self.assertIsNotNone(token)
        return client.post(path, data={**fields, 'csrf_token': token[1]})

    def register_and_login(self, client, email, donor=False):
        password = 'Local-Demo-Password-456'
        fields = dict(first_name='Demo', last_name='Person', email=email, phone='9876543210',
                      password=password, confirm_password=password, blood_type='O+', accept_terms='y')
        if donor:
            fields['is_donor'] = 'y'
        self.assertEqual(self.post_form(client, '/signup', **fields).status_code, 302)
        self.assertEqual(self.post_form(client, '/login', email=email, password=password).status_code, 302)

    def test_request_and_donation_workflow(self):
        with app.app_context():
            init_db()
        self.addCleanup(self.drop_tables)
        donor = app.test_client()
        requester = app.test_client()
        self.register_and_login(donor, 'donor@example.com', donor=True)
        self.register_and_login(requester, 'requester@example.com')
        self.assertEqual(requester.get('/dashboard').status_code, 200)
        future = (date.today() + timedelta(days=7)).isoformat()
        result = self.post_form(
            requester, '/request-blood', patient_name='Demo Person', blood_type='O+',
            units_required='1', required_date=future, hospital_name='Demo Hospital',
            hospital_address='Demo Address', city='Bengaluru',
            contact_name='Demo Person', contact_phone='9876543210',
        )
        self.assertEqual(result.status_code, 302)
        self.assertEqual(len(donor.get('/api/notifications').json), 1)
        self.assertEqual(donor.post('/api/notifications/mark-read').status_code, 400)
        self.assertFalse(donor.get('/api/notifications').json[0]['is_read'])
        self.assertEqual(self.post_form(donor, '/profile', date_of_birth='2000-01-01').status_code, 302)
        profile = donor.get('/profile').get_data(as_text=True)
        token = re.search(r'name="csrf_token"[^>]+value="([^"]+)"', profile)[1]
        self.assertEqual(
            donor.post('/api/notifications/mark-read', headers={'X-CSRFToken': token}).status_code, 200
        )
        self.assertTrue(donor.get('/api/notifications').json[0]['is_read'])
        self.assertEqual(donor.get('/logout').status_code, 405)
        self.assertEqual(donor.post('/logout').status_code, 400)
        result = self.post_form(donor, '/schedule-donation', donation_date=future, location='Other')
        self.assertEqual(result.status_code, 302)
        self.assertEqual(donor.get('/donation-history').status_code, 200)
        with app.app_context():
            self.assertEqual(BloodRequest.query.count(), 1)
            self.assertEqual(Donation.query.one().status, 'scheduled')
        self.assertEqual(donor.post('/logout', data={'csrf_token': token}).status_code, 302)
        login = self.post_form(donor, '/login?next=https://example.com',
                               email='donor@example.com', password='Local-Demo-Password-456')
        self.assertEqual(login.location, '/dashboard')

    @staticmethod
    def drop_tables():
        with app.app_context():
            db.drop_all()
