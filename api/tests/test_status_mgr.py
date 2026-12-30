"""Phase 6 tests (fake database, no internet, no Gemini). Run: python -m unittest discover -s tests -v

They prove our own rules: statuses are seller-entered and labelled, rejection needs a reason, a rejection
unlocks Phase 5 retry, our data problems are found, the AI answer is validated and kept away from facts,
and alerts appear. They do NOT prove anything about Meesho's real statuses or the real Gemini answers.
"""
import datetime
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import catalog_gen as G
import catalog_ai
import status_mgr as S
import upload_mgr as U
from test_catalog_gen import UID
from test_upload_mgr import setup, items, P1, CAT


def ago(days):
    return (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=days)).isoformat()


class Status(unittest.TestCase):
    def test_set_status_saves_row_and_history(self):
        fs = setup()
        S.set_status(fs, UID, P1, 'pending')
        S.set_status(fs, UID, P1, 'rejected', reason='Image 1 has a watermark')
        self.assertEqual(len(fs.tables['catalog_status']), 1)
        self.assertEqual(fs.tables['catalog_status'][0]['status'], 'rejected')
        self.assertEqual(fs.tables['catalog_status'][0]['source'], 'seller')
        self.assertEqual([h['status'] for h in fs.tables['catalog_status_history']], ['pending', 'rejected'])

    def test_rejected_needs_a_reason_and_status_must_be_known(self):
        fs = setup()
        with self.assertRaises(G.GenError):
            S.set_status(fs, UID, P1, 'rejected')
        with self.assertRaises(G.GenError):
            S.set_status(fs, UID, P1, 'live')
        with self.assertRaises(G.GenError):
            S.set_status(fs, UID, '00000009-0000-0000-0000-000000000000', 'pending')

    def test_rejection_unlocks_phase5_retry(self):
        fs = setup()
        U.queue_batch(fs, UID, CAT, [P1])
        iid = items(fs)[0]['id']
        U.act(fs, UID, [iid], 'submit'); U.act(fs, UID, [iid], 'confirm')
        self.assertEqual(U.queue_batch(fs, UID, CAT, [P1])['queued'], 0)  # blocked: already confirmed
        r = S.set_status(fs, UID, P1, 'rejected', reason='Price must be below MRP')
        self.assertTrue(r['upload_unlocked_for_retry'])
        self.assertEqual(items(fs)[0]['status'], 'meesho_error')
        self.assertEqual(U.queue_batch(fs, UID, CAT, [P1])['queued'], 1)  # fixed re-upload allowed
        self.assertEqual(sorted(i['attempt_no'] for i in items(fs)), [1, 2])

    def test_approved_status_does_not_touch_uploads(self):
        fs = setup()
        U.queue_batch(fs, UID, CAT, [P1])
        S.set_status(fs, UID, P1, 'approved')
        self.assertEqual(items(fs)[0]['status'], 'file_ready')


class Problems(unittest.TestCase):
    def entry(self, fs):
        return G.load_products(fs, [P1])[0]

    def test_finds_missing_and_wrong_data(self):
        fs = setup()
        fs.tables['products'][0]['description'] = ''
        fs.tables['product_pricing'][0]['selling_price'] = 999
        fs.tables['products'][0]['catalog_status'] = 'draft'
        fields = {p['field'] for p in S.problems(self.entry(fs))}
        self.assertTrue({'Description', 'Price', 'Photos', 'Catalog'} <= fields, fields)

    def test_clean_product_only_reports_missing_photo_in_this_fixture(self):
        fs = setup()
        fields = {p['field'] for p in S.problems(self.entry(fs))}
        self.assertEqual(fields, {'Photos'})  # fixture has no processed photo

    def test_unconfirmed_ai_values_are_reported(self):
        fs = setup()
        fs.tables['product_attributes'].append({'product_id': P1, 'key': 'sleeve', 'value': 'Short', 'source': 'ai', 'confirmed': False})
        self.assertIn('Details', {p['field'] for p in S.problems(self.entry(fs))})

    def test_hints_point_to_fields_never_values(self):
        h = S.hints_for('Image is blurry and the MRP is wrong')
        self.assertEqual([x['field'] for x in h], ['Photos', 'Price'])
        self.assertEqual(S.hints_for('something unknown'), [])
        tax = S.hints_for('Wrong HSN code')[0]
        self.assertIn('Only you', tax['tip'])


class AI(unittest.TestCase):
    def good(self, **kw):
        d = {'explanation': 'The photo has a watermark.', 'fields_to_check': ['Photos'],
             'title_suggestion': 'Maroon printed top for women', 'description_suggestion': None}
        d.update(kw)
        import json
        return lambda images, prompt: json.dumps(d)

    def rejected(self):
        fs = setup()
        S.set_status(fs, UID, P1, 'rejected', reason='Image 1 has a watermark')
        return fs

    def test_needs_a_recorded_reason_first(self):
        fs = setup()
        with self.assertRaises(G.GenError):
            S.suggest(fs, P1, call=self.good())

    def test_suggestion_is_returned_with_our_own_findings_and_a_note(self):
        fs = self.rejected()
        r = S.suggest(fs, P1, call=self.good())
        self.assertEqual(r['fields_to_check'], ['Photos'])
        self.assertTrue(r['problems'] and r['hints'] and 'Nothing is changed' in r['note'])

    def test_prompt_contains_rejection_and_forbids_facts(self):
        fs = self.rejected()
        seen = {}

        def call(images, prompt):
            seen['p'] = prompt
            return '{"explanation": "x"}'
        S.suggest(fs, P1, call=call)
        self.assertIn('watermark', seen['p'])
        self.assertIn('NEVER give or guess fabric', seen['p'])

    def test_invented_facts_in_wording_are_dropped(self):
        fs = self.rejected()
        r = S.suggest(fs, P1, call=self.good(title_suggestion='Cotton top GST 5% at Rs. 299',
                                             description_suggestion='Length 32 cm, soft cotton'))
        self.assertIsNone(r['title_suggestion'])
        self.assertIsNone(r['description_suggestion'])

    def test_unreadable_ai_answer_is_an_error_not_a_guess(self):
        fs = self.rejected()
        with self.assertRaises(catalog_ai.AIError):
            S.suggest(fs, P1, call=lambda i, p: 'not json at all')
        with self.assertRaises(catalog_ai.AIError):
            S.suggest(fs, P1, call=lambda i, p: '[1,2]')


class Alerts(unittest.TestCase):
    def test_rejected_and_old_pending_and_unconfirmed_alerts(self):
        fs = setup(2)
        P2 = '00000002-0000-0000-0000-000000000000'
        S.set_status(fs, UID, P1, 'rejected', reason='Bad image')
        S.set_status(fs, UID, P2, 'pending')
        fs.tables['catalog_status'][1]['updated_at'] = ago(5)
        a = S.alerts(fs)
        self.assertEqual(sorted(x['level'] for x in a), ['error', 'warn'])
        self.assertTrue(any('Bad image' in x['text'] for x in a))
        self.assertTrue(any('Pending for 5 days' in x['text'] for x in a))

    def test_fresh_pending_has_no_alert(self):
        fs = setup()
        S.set_status(fs, UID, P1, 'pending')
        self.assertEqual(S.alerts(fs), [])

    def test_submitted_but_never_confirmed_alert(self):
        fs = setup()
        U.queue_batch(fs, UID, CAT, [P1])
        iid = items(fs)[0]['id']
        U.act(fs, UID, [iid], 'submit')
        items(fs)[0]['updated_at'] = ago(3)
        self.assertTrue(any('not confirmed yet' in x['text'] for x in S.alerts(fs)))


if __name__ == '__main__':
    unittest.main()
