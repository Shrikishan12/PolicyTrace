import unittest
from unittest.mock import patch
from src.policy import analysis_pipeline as pipeline


class SelectiveGroqTests(unittest.TestCase):
    def test_clear_sentence_skips_review_but_conditional_sentence_is_reviewed(self):
        text = ('We share personal data with our service providers. '
                'If you provide information, we use it only for research.')
        with patch.object(pipeline, 'review_with_groq', return_value=None) as review:
            claims = pipeline.analyze_policy_claims(text)
        self.assertTrue(claims)
        review.assert_called_once()
        self.assertIn('If you', review.call_args.args[0])

    def test_review_cannot_drop_condition_or_flip_denial(self):
        sentence = 'If you provide information, we do not share it with third parties.'
        claim = dict(sentence=sentence, action='share', polarity='denies',
                     condition='If you provide information', entity='third parties',
                     actor='we', data_object='information')
        for output in ([], [{**claim, 'condition': None}], [{**claim, 'polarity': 'affirms'}]):
            with self.subTest(output=output):
                self.assertEqual(pipeline.safe_review(sentence, [claim], output), [claim])
