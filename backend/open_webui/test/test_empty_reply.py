"""Run with: python -m unittest open_webui.test.test_empty_reply (from backend/)."""

import unittest

from open_webui.utils.tool_calling import EMPTY_REPLY_PROMPT, empty_reply_payload, number_tool_call_delta


def number(*deltas):
    """Feed streamed deltas the way the reply handler does and return the index each one got."""
    calls = []
    for delta in deltas:
        number_tool_call_delta(delta, calls)
        if not any(call['index'] == delta['index'] for call in calls):
            calls.append(delta)
    return [delta['index'] for delta in deltas]


class EmptyReplyTest(unittest.TestCase):
    def test_keeps_the_index_the_provider_sent(self):
        self.assertEqual(number({'index': 3, 'id': 'a'}, {'index': 3}, {'index': 4, 'id': 'b'}), [3, 3, 4])

    def test_calls_without_index_stay_apart(self):
        self.assertEqual(
            number(
                {'id': 'a', 'function': {'name': 'one', 'arguments': '{"x"'}},
                {'function': {'arguments': ': 1}'}},
                {'id': 'b', 'function': {'name': 'two'}},
                {'id': 'a', 'function': {'arguments': ''}},
            ),
            [0, 0, 1, 0],
        )

    def test_calls_without_index_and_id_are_told_apart_by_name(self):
        self.assertEqual(number({'function': {'name': 'one'}}, {'function': {'name': 'two'}}), [0, 1])

    def test_asking_again_leaves_the_history_alone(self):
        payload = {'model': 'm', 'tools': [{}], 'messages': [{'role': 'user', 'content': 'hi'}]}
        again = empty_reply_payload(payload)
        self.assertEqual(again['messages'][-1], {'role': 'user', 'content': EMPTY_REPLY_PROMPT})
        self.assertEqual(again['tools'], [{}])
        self.assertEqual(len(payload['messages']), 1)


if __name__ == '__main__':
    unittest.main()
