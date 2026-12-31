"""Run with: python -m unittest open_webui.test.test_workflow_mcp (from backend/)."""

import unittest

from open_webui.models.workflows import WorkflowModel
from open_webui.utils.workflow_engine import WorkflowError
from open_webui.utils.workflow_mcp import check_mcp, describe, item_of, tools_of


def workflow(name: str, mcp: dict | None, active: bool = True, **trigger) -> WorkflowModel:
    data = {'nodes': [{'id': 'in', 'data': {'kind': 'input', 'label': 'Vào', 'mcp': mcp, **trigger}}], 'edges': []}
    return WorkflowModel(id=name, user_id='u', name=name, data=data, is_active=active, created_at=0, updated_at=0)


class Tools(unittest.TestCase):
    def test_only_workflows_that_are_on_and_shared(self):
        shared = {'description': 'a'}
        found = tools_of([workflow('A', shared), workflow('B', shared, active=False), workflow('C', None)])
        self.assertEqual(list(found), ['a'])

    def test_names(self):
        shared = {'description': 'x'}
        names = ['Đơn hàng từ Gmail', 'đơn hàng: từ GMAIL', '日本', 'x' * 90]
        found = list(tools_of([workflow(name, shared) for name in names]))
        self.assertEqual(found[:3], ['don_hang_tu_gmail', 'don_hang_tu_gmail_2', 'agent'])
        self.assertTrue(all(len(name) <= 40 for name in found))

    def test_text_input(self):
        flow = workflow('A', {'description': 'a', 'message': 'Số ngày'}, message='7')
        tool = describe('a', flow)
        self.assertEqual(tool.input_schema['properties'], {'message': {'type': 'string', 'description': 'Số ngày'}})
        self.assertEqual(item_of(tool, flow, {'message': '30'}), '30')
        self.assertEqual(item_of(tool, flow, {}), '7')
        flow = workflow('A', {'description': 'a'})
        self.assertEqual(item_of(describe('a', flow), flow, {}), {'trigger': 'mcp'})

    def test_named_inputs(self):
        fields = [
            {'name': 'days', 'type': 'number', 'note': 'Số ngày'},
            {'name': 'shop', 'type': 'text', 'optional': True},
            {'name': 'mail', 'type': 'flag', 'optional': True},
        ]
        flow = workflow('A', {'description': 'a', 'fields': fields})
        tool = describe('a', flow)
        self.assertEqual(tool.input_schema['required'], ['days'])
        self.assertEqual(tool.input_schema['properties']['days'], {'type': 'number', 'description': 'Số ngày'})
        self.assertEqual(item_of(tool, flow, {'days': 30}), {'days': 30, 'shop': '', 'mail': False})
        for wrong in ({}, {'days': 'x'}, {'days': 1, 'other': 2}):
            with self.assertRaises(WorkflowError):
                item_of(tool, flow, wrong)

    def test_settings(self):
        check_mcp({'description': 'a', 'fields': [{'name': 'so_ngay'}]})
        for wrong in (
            {},
            {'description': ' '},
            {'description': 'a', 'fields': [{'name': ''}]},
            {'description': 'a', 'fields': [{'name': 'số ngày'}]},
            {'description': 'a', 'fields': [{'name': 'a'}, {'name': 'a'}]},
            {'description': 'a', 'fields': [{'name': f'a{i}'} for i in range(21)]},
        ):
            with self.assertRaises(WorkflowError, msg=wrong):
                check_mcp(wrong)


if __name__ == '__main__':
    unittest.main()
