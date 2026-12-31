"""Run with: python -m unittest open_webui.test.test_workflow_engine (from backend/)."""

import json
import time
import unittest
from contextlib import asynccontextmanager

from open_webui.utils import workflow_engine as engine
from open_webui.utils.workflow_engine import (
    Execution,
    Refused,
    Scope,
    WorkflowError,
    check,
    fit_arguments,
    render,
    render_url,
    resolve,
)


def flow(steps: dict[str, dict], links: list[tuple]) -> dict:
    return {
        'nodes': [{'id': id, 'data': {'label': id, **data}} for id, data in steps.items()],
        'edges': [{'source': l[0], 'target': l[1], 'sourceHandle': l[2] if len(l) > 2 else None} for l in links],
    }


def line(**steps: dict) -> dict:
    ids = ['in', *steps, 'out']
    return flow({'in': {'kind': 'input'}, **steps, 'out': {'kind': 'output'}}, list(zip(ids, ids[1:])))


class Fake:
    def __init__(self, replies=(), http=()):
        self.replies, self.responses = list(replies), list(http)
        self.bodies, self.requests, self.called = [], [], []

    async def complete(self, body):
        self.bodies.append(json.loads(json.dumps(body)))
        reply = self.replies.pop(0) if self.replies else 'ok'
        return reply if isinstance(reply, dict) else {'content': reply}

    async def load_tools(self, ids):
        async def call(arguments):
            self.called.append(arguments)
            return {'sum': arguments['a'] + arguments['b']}

        return {'add': {'spec': {'name': 'add'}, 'call': call}}

    async def http(self, request, credential):
        self.requests.append((request, credential))
        status, text = self.responses.pop(0)
        return {'status': status, 'text': text}

    async def code(self, code, inputs, prints):
        prints.append('log')
        return eval(code, {}, inputs)

    @asynccontextmanager
    async def mcp(self, server):
        async def call(tool, arguments):
            self.called.append((server, tool, arguments))
            if arguments.get('fail'):
                raise WorkflowError('tool failed')
            return [{'n': 1}, {'n': 2}] if tool == 'many' else f'{tool} ok'

        yield call

    async def subflow(self, id, items, depth):
        return [{'from': id, 'count': len(items)}]

    async def read_mail(self, query, limit, credential):
        self.requests.append((query, limit, credential))
        return self.responses[:limit], len(self.responses)

    async def send_mail(self, mail, credential):
        self.requests.append((mail, credential))
        return mail['to'] or ['me@example.com']


class WorkflowTest(unittest.IsolatedAsyncioTestCase):
    async def run_flow(self, workflow, *items, services=None, **options):
        self.trace = []

        async def report(event):
            if event['status'] != 'running':
                self.trace.append(event)

        result = await Execution(workflow, services or Fake(), report=report, **options).run(list(items))
        return result.items if result.reached else None

    def ran(self):
        return [event['nodeId'] for event in self.trace]

    async def test_if_splits_items_and_branches_meet_again(self):
        workflow = flow(
            {
                'in': {'kind': 'input'},
                'if': {'kind': 'if', 'conditions': [{'left': '{{ $json.n }}', 'op': 'gt', 'right': '10'}]},
                'big': {'kind': 'set', 'fields': [{'name': 'big', 'value': '{{ $json.n }}'}]},
                'small': {'kind': 'set', 'value': 'nhỏ {{ $json.n }}'},
                'out': {'kind': 'output'},
            },
            [('in', 'if'), ('if', 'big', 'true'), ('if', 'small', 'false'), ('big', 'out'), ('small', 'out')],
        )
        self.assertEqual(await self.run_flow(workflow, {'n': 12}, {'n': 2}), [{'big': 12}, 'nhỏ 2'])
        await self.run_flow(workflow, {'n': 12})
        self.assertEqual(self.ran(), ['in', 'if', 'big', 'out'])

    async def test_and_or_conditions_and_missing_fields(self):
        conditions = [{'left': '{{ $json.a }}', 'op': 'empty'}, {'left': '{{ $json.b }}', 'op': 'equals', 'right': 'x'}]
        self.assertTrue(engine.conditions_hold({'conditions': conditions}, Scope({'b': 'x'})))
        self.assertFalse(engine.conditions_hold({'conditions': conditions}, Scope({'a': 1, 'b': 'x'})))
        self.assertTrue(engine.conditions_hold({'conditions': conditions, 'combine': 'or'}, Scope({'a': 1, 'b': 'x'})))
        with self.assertRaises(WorkflowError):
            engine.holds({'left': '{{ $json.zz }}', 'op': 'equals', 'right': ''}, Scope({}))

    async def test_switch_uses_first_matching_rule_and_fallback(self):
        workflow = flow(
            {
                'in': {'kind': 'input'},
                's': {
                    'kind': 'switch',
                    'left': '{{ $json }}',
                    'rules': [{'op': 'equals', 'right': 'a'}, {'op': 'contains', 'right': 'a'}],
                },
                'one': {'kind': 'set', 'value': '1{{ $json }}'},
                'two': {'kind': 'set', 'value': '2{{ $json }}'},
                'rest': {'kind': 'set', 'value': 'x{{ $json }}'},
                'out': {'kind': 'output'},
            },
            [('in', 's'), ('s', 'one', 'r0'), ('s', 'two', 'r1'), ('s', 'rest', 'else')]
            + [(id, 'out') for id in ('one', 'two', 'rest')],
        )
        self.assertEqual(sorted(await self.run_flow(workflow, 'a', 'ba', 'c')), ['1a', '2ba', 'xc'])

    async def test_loop_runs_its_body_per_batch_then_continues_once(self):
        workflow = flow(
            {
                'in': {'kind': 'input'},
                'loop': {'kind': 'loop', 'size': 2},
                'sum': {'kind': 'code', 'code': 'sum(items)'},
                'out': {'kind': 'output'},
            },
            [('in', 'loop'), ('loop', 'sum', 'loop'), ('sum', 'loop'), ('loop', 'out', 'done')],
        )
        self.assertEqual(await self.run_flow(workflow, 1, 2, 3, 4, 5), [3, 7, 5])
        self.assertEqual(self.ran(), ['in', 'sum', 'sum', 'sum', 'loop', 'out'])
        self.assertEqual(self.trace[1]['logs'], 'log')
        await self.run_flow(workflow, 1, 2, 3, until='sum')
        self.assertEqual(self.ran(), ['in', 'sum', 'loop'])
        # Stopping inside the loop is not a failure of the loop.
        self.assertFalse([event for event in self.trace if event.get('error')])

    async def test_nested_loops_and_dead_ends_inside_them(self):
        workflow = flow(
            {
                'in': {'kind': 'input'},
                'a': {'kind': 'loop'},
                'split': {'kind': 'list', 'operation': 'split'},
                'b': {'kind': 'loop'},
                'x': {'kind': 'code', 'code': '[i * 10 for i in items]'},
                'side': {'kind': 'set', 'value': 'bỏ'},
                'out': {'kind': 'output'},
            },
            [
                ('in', 'a'),
                ('a', 'split', 'loop'),
                ('split', 'b'),
                ('b', 'x', 'loop'),
                ('x', 'b'),
                ('x', 'side'),
                ('b', 'a', 'done'),
                ('a', 'out', 'done'),
            ],
        )
        self.assertEqual(await self.run_flow(workflow, [1, 2], [3]), [10, 20, 30])

    def test_rejects_graphs_that_cannot_run(self):
        loop = {'in': {'kind': 'input'}, 'l': {'kind': 'loop'}, 'x': {'kind': 'set'}, 'out': {'kind': 'output'}}
        for steps, links, message in [
            ({'in': {'kind': 'input'}}, [], 'đúng một'),
            ({**loop}, [('in', 'x'), ('x', 'l'), ('l', 'x', 'done'), ('l', 'out', 'done')], 'Phát hiện vòng lặp'),
            ({**loop}, [('in', 'l'), ('l', 'x', 'loop'), ('l', 'out', 'done')], 'quay lại'),
            ({**loop}, [('in', 'l'), ('l', 'x', 'loop'), ('x', 'l'), ('x', 'out')], 'cổng Xong'),
            ({**loop}, [('in', 'l'), ('in', 'x'), ('l', 'x', 'loop'), ('x', 'l'), ('l', 'out', 'done')], 'bên ngoài'),
            ({**loop, 'y': {'kind': 'eval'}}, [], 'không được hỗ trợ'),
            ({**loop}, [('in', 'zz')], 'không tồn tại'),
        ]:
            with self.subTest(message), self.assertRaisesRegex(WorkflowError, message):
                check(flow(steps, links))
        with self.assertRaisesRegex(WorkflowError, 'Chọn model'):
            check(line(ai={'kind': 'ai'}))
        # A loose step is ignored, as in n8n.
        check(flow({**loop, 'http': {'kind': 'http'}}, [('in', 'out')]))

    async def test_failures_stop_continue_or_take_the_error_branch(self):
        http = {'kind': 'http', 'url': 'https://a.test/{{ $json }}'}
        with self.assertRaisesRegex(WorkflowError, 'HTTP 500'):
            await self.run_flow(line(http=http), 'x', services=Fake(http=[(500, 'no')]))
        self.assertEqual(self.trace[-1]['status'], 'error')

        services = Fake(http=[(500, 'no'), (200, '{"ok":1}')])
        items = await self.run_flow(line(http={**http, 'onError': 'continue'}), 'x', 'y', services=services)
        self.assertEqual(items, [{'error': 'HTTP 500: no', 'input': 'x'}, {'ok': 1}])

        workflow = line(http={**http, 'onError': 'branch'})
        workflow['nodes'].append({'id': 'e', 'data': {'label': 'e', 'kind': 'set', 'value': 'lỗi {{ $json.input }}'}})
        workflow['edges'] += [
            {'source': 'http', 'target': 'e', 'sourceHandle': 'error'},
            {'source': 'e', 'target': 'out'},
        ]
        services = Fake(http=[(500, 'no'), (200, '7')])
        self.assertEqual(await self.run_flow(workflow, 'x', 'y', services=services), ['7', 'lỗi x'])

    async def test_retries_only_the_failing_item(self):
        services = Fake(http=[(200, 'a'), (503, ''), (200, 'b')])
        step = {'kind': 'http', 'url': 'https://a.test/{{ $json }}', 'retries': 2, 'retryWait': 0.01}
        self.assertEqual(await self.run_flow(line(http=step), 1, 2, services=services), ['a', 'b'])
        self.assertEqual([r['url'][-1] for r, _ in services.requests], ['1', '2', '2'])

    async def test_stop_step_cannot_be_continued(self):
        with self.assertRaisesRegex(WorkflowError, 'dừng x'):
            await self.run_flow(line(stop={'kind': 'stop', 'value': 'dừng {{ $json }}', 'onError': 'continue'}), 'x')

    async def test_http_escapes_values_and_hides_secrets_from_the_trace(self):
        services = Fake(http=[(200, '[1,2]')])
        step = {
            'kind': 'http',
            'method': 'POST',
            'url': 'https://a.test/?key=abc&q={{ $json }}',
            'headers': {'X-Shop': 'secret', 'Accept': 'a/b'},
            'body': '{"q": "{{ $json }}"}',
            'credential': 'c1',
        }
        self.assertEqual(await self.run_flow(line(http=step), 'a&b="1"\n', services=services), [1, 2])
        request, credential = services.requests[0]
        self.assertTrue(request['url'].endswith('q=a%26b%3D%221%22%0A'))
        self.assertEqual(json.loads(request['body']), {'q': 'a&b="1"\n'})
        self.assertEqual((credential, request['headers']['X-Shop']), ('c1', 'secret'))
        shown = json.dumps(self.trace)
        self.assertNotIn('secret', shown)
        self.assertNotIn('key=abc', shown)

    async def test_skills_reach_only_the_next_ai_step(self):
        services = Fake(['một', 'hai'])
        steps = {
            's': {'kind': 'skill', 'skill': 'report'},
            'a': {'kind': 'ai', 'model': 'm', 'prompt': 'Viết {{ $json }}', 'instruction': 'Ngắn.'},
            'b': {'kind': 'ai', 'model': 'm'},
        }
        history = [{'role': 'user', 'content': 'trước'}]
        self.assertEqual(await self.run_flow(line(**steps), 'x', services=services, messages=history), ['hai'])
        self.assertEqual(services.bodies[0]['skill_ids'], ['report'])
        self.assertEqual(
            services.bodies[0]['messages'],
            [{'role': 'system', 'content': 'Viết x\nNgắn.'}, *history, {'role': 'user', 'content': 'x'}],
        )
        self.assertNotIn('skill_ids', services.bodies[1])
        self.assertEqual(services.bodies[1]['messages'][-1]['content'], 'một')

    async def test_ai_calls_tools_until_it_answers(self):
        call = {'id': 'c', 'function': {'name': 'add', 'arguments': '{"a":1,"b":2}'}}
        services = Fake([{'tool_calls': [call], 'usage': {'total_tokens': 5}}, '```json\n[{"t":3}]\n```'])
        step = {'kind': 'ai', 'model': 'm', 'tools': ['calc'], 'json': True}
        self.assertEqual(await self.run_flow(line(ai=step), 'x', services=services), [{'t': 3}])
        self.assertEqual(services.called, [{'a': 1, 'b': 2}])
        self.assertEqual(services.bodies[1]['messages'][-1]['content'], '{"sum": 3}')
        self.assertEqual((self.trace[1]['calls'][0]['name'], self.trace[1]['tokens']), ('add', 5))

    async def test_list_operations(self):
        rows = [{'n': 2, 'c': 'x'}, {'n': 10, 'c': 'y'}, {'n': 1, 'c': 'x'}]
        for step, expected in [
            ({'operation': 'sort', 'field': 'n'}, [rows[2], rows[0], rows[1]]),
            ({'operation': 'sort', 'field': 'n', 'descending': True}, [rows[1], rows[0], rows[2]]),
            ({'operation': 'limit', 'count': 1, 'last': True}, [rows[2]]),
            ({'operation': 'unique', 'field': 'c'}, rows[:2]),
            ({'operation': 'aggregate', 'field': 'n'}, [{'n': [2, 10, 1]}]),
            ({'operation': 'aggregate'}, [{'data': rows}]),
        ]:
            with self.subTest(step):
                self.assertEqual(await self.run_flow(line(l={'kind': 'list', **step}), *rows), expected)
        split = line(l={'kind': 'list', 'operation': 'split', 'field': 'a.b'})
        self.assertEqual(await self.run_flow(split, {'a': {'b': [1, 2]}}), [1, 2])

    async def test_merge_modes(self):
        def merge(**data):
            return flow(
                {
                    'in': {'kind': 'input'},
                    'a': {'kind': 'code', 'code': "[{'id': 1, 'a': 1}, {'id': 2, 'a': 2}]"},
                    'b': {'kind': 'code', 'code': "[{'id': 2, 'b': 3}]"},
                    'm': {'kind': 'merge', **data},
                    'out': {'kind': 'output'},
                },
                [('in', 'a'), ('in', 'b'), ('a', 'm'), ('b', 'm'), ('m', 'out')],
            )

        self.assertEqual(len(await self.run_flow(merge(), 1)), 3)
        self.assertEqual(await self.run_flow(merge(mode='key', field='id'), 1), [{'id': 2, 'a': 2, 'b': 3}])
        self.assertEqual(
            await self.run_flow(merge(mode='position'), 1), [{'id': 2, 'a': 1, 'b': 3}, {'id': 2, 'a': 2}]
        )

    async def test_pins_apply_only_when_asked(self):
        workflow = line(a={'kind': 'set', 'value': 'thật', 'pin': '["ghim"]'})
        self.assertEqual(await self.run_flow(workflow, 'x', use_pins=True), ['ghim'])
        self.assertEqual(await self.run_flow(workflow, 'x'), ['thật'])
        workflow['nodes'][1]['data']['disabled'] = True
        self.assertEqual(await self.run_flow(workflow, 'x', use_pins=True), ['x'])

    async def test_subflow_output_template_and_empty_result(self):
        workflow = line(s={'kind': 'subflow', 'workflow': 'w'})
        workflow['nodes'][-1]['data']['value'] = '{{ $json.count }}'
        self.assertEqual(await self.run_flow(workflow, 1, 2), [2])
        filtered = line(f={'kind': 'filter', 'conditions': [{'left': '{{ $json }}', 'op': 'equals', 'right': 'no'}]})
        self.assertIsNone(await self.run_flow(filtered, 'x'))
        with self.assertRaisesRegex(WorkflowError, 'quá 5 cấp'):
            Execution(workflow, Fake(), depth=6)

    def test_expressions_read_paths_and_nothing_else(self):
        scope = Scope({'a': [{'tên b': 1}], 'u': 'https://a.b'}, nodes={'Bước 1': ['{"k": "v"}']}, items=[0])
        self.assertEqual(resolve('$json.a[0]["tên b"]', scope), 1)
        self.assertEqual(render('{{name}} {{ $node["Bước 1"].json.k }} {{$json.a}}', scope), '{{name}} v [{"tên b": 1}]')
        self.assertEqual(render_url('{{ $json.u }}/x', scope), 'https://a.b/x')
        for bad in ('$json.__class__', '$json.a.append', '$json.a()', '$json.zz', '$env.KEY', '$json.a[9]'):
            with self.subTest(bad), self.assertRaises(WorkflowError):
                resolve(bad, scope)

    async def test_mail_is_one_item_per_message_or_all_in_one(self):
        fake = Fake(http=[{'subject': 'a'}, {'subject': 'b'}])
        step = {'kind': 'mail', 'query': 'from:{{ $json.who }} OR is:starred', 'hours': '{{ $json.hours }}', 'count': 5}
        found = await self.run_flow(line(mail=step), {'who': 'an', 'hours': 72}, services=fake)
        self.assertEqual(found, [{'subject': 'a'}, {'subject': 'b'}])
        query, limit, credential = fake.requests[0]
        self.assertRegex(query, r'^\(from:an OR is:starred\) after:\d+ -in:drafts$')
        self.assertAlmostEqual(int(query.split('after:')[1].split()[0]), time.time() - 72 * 3600, delta=5)
        self.assertEqual((limit, credential), (5, None))
        # A report still runs on a day without mail.
        self.assertEqual(
            await self.run_flow(line(mail={'kind': 'mail', 'together': True}), 'x', services=Fake()),
            [{'found': 0, 'count': 0, 'mails': []}],
        )
        with self.assertRaises(WorkflowError):
            await self.run_flow(line(mail={'kind': 'mail', 'hours': '0'}), 'x')

    async def test_a_refused_login_is_not_tried_again(self):
        class Locked(Fake):
            async def read_mail(self, *args):
                self.requests.append(args)
                raise Refused('sai mật khẩu')

        fake = Locked()
        with self.assertRaisesRegex(WorkflowError, 'sai mật khẩu'):
            await self.run_flow(line(mail={'kind': 'mail', 'retries': 5, 'retryWait': 60}), 'x', services=fake)
        self.assertEqual(len(fake.requests), 1)

    async def test_sendmail_checks_what_it_sends(self):
        fake = Fake()
        step = {'kind': 'sendmail', 'subject': 'Báo cáo\n{{ $json.day }}', 'value': '{{ $json.text }}', 'word': True}
        sent = await self.run_flow(line(send=step), {'day': '29/12', 'text': '# Việc'}, services=fake)
        self.assertEqual(sent[0]['to'], ['me@example.com'])
        self.assertEqual(
            fake.requests, [({'to': [], 'subject': 'Báo cáo 29/12', 'text': '# Việc', 'word': True}, None)]
        )
        for wrong in ({'to': 'an@example.com, x'}, {'to': 'a@b.vn\nBcc: c'}, {'value': ' '}, {'subject': ''}):
            with self.assertRaises(WorkflowError):
                await self.run_flow(line(send={**step, **wrong}), {'day': 1, 'text': 'a'}, services=fake)
        self.assertEqual(len(fake.requests), 1)

    async def test_mcp_fills_arguments_for_every_item(self):
        fake = Fake()
        arguments = {'q': '{{ $json.name }}', 'max': '{{ $json.n }}', 'filter': '{"in": "{{ $json.name }}"}'}
        step = {'kind': 'mcp', 'server': 'server:mcp:shop', 'tool': 'find', 'arguments': arguments}
        found = await self.run_flow(line(m=step), {'name': 'a"b', 'n': 1}, {'name': 'c', 'n': 2}, services=fake)
        self.assertEqual(found, ['find ok', 'find ok'])
        self.assertEqual(
            fake.called,
            [
                ('server:mcp:shop', 'find', {'q': 'a"b', 'max': 1, 'filter': {'in': 'a"b'}}),
                ('server:mcp:shop', 'find', {'q': 'c', 'max': 2, 'filter': {'in': 'c'}}),
            ],
        )
        many = {**step, 'tool': 'many', 'arguments': {}}
        self.assertEqual(await self.run_flow(line(m=many), 'x'), [{'n': 1}, {'n': 2}])
        failing = {**step, 'arguments': {'fail': 'yes'}, 'onError': 'continue'}
        self.assertEqual(await self.run_flow(line(m=failing), 'x'), [{'error': 'tool failed', 'input': 'x'}])
        with self.assertRaisesRegex(WorkflowError, 'Chọn công cụ MCP'):
            check(line(m={'kind': 'mcp', 'server': 'server:mcp:shop'}))

    def test_arguments_take_the_types_a_tool_asks_for(self):
        optional = {'anyOf': [{'type': 'integer'}, {'type': 'null'}]}
        schema = {
            'type': 'object',
            'properties': {
                'q': {'type': 'string'},
                'max': optional,
                'on': {'type': 'boolean'},
                'tags': {'type': 'array', 'items': {'type': 'string'}},
                'any': {},
            },
            'required': ['q'],
        }
        typed = {'q': 30, 'max': '5', 'on': 'true', 'tags': '["a"]', 'any': '7'}
        self.assertEqual(
            fit_arguments(typed, schema), {'q': '30', 'max': 5, 'on': True, 'tags': ['a'], 'any': '7'}
        )
        self.assertEqual(fit_arguments({'q': '', 'max': '', 'on': None}, schema), {'q': ''})
        for wrong in ({}, {'q': None}, {'q': 'a', 'max': 'nhiều'}, {'q': 'a', 'tags': '[1]'}):
            with self.assertRaises(Refused, msg=wrong):
                fit_arguments(wrong, schema)
        # A schema that points elsewhere, or is broken, is left to the tool's own server.
        self.assertEqual(fit_arguments({'a': 'x'}, {'properties': {'a': {'$ref': 'http://127.0.0.1/x'}}}), {'a': 'x'})
        self.assertEqual(fit_arguments({'a': 'x'}, {'type': 5}), {'a': 'x'})


if __name__ == '__main__':
    unittest.main()
