"""Deterministic contract fixture, not a model or production grader."""
import json
import sys


def run(request):
    skill, data = request['skill'], request['input']
    if skill == 'examiner':
        lectures = data['lectures']
        lec, segment = next(((l, s) for l in lectures for s in l['segments'] if '기본키는 행을 고유하게 식별하며 NULL을 허용하지 않는다.' in s['text']), (lectures[0], lectures[0]['segments'][0]))
        seed = '기본키는 행을 고유하게 식별하며 NULL을 허용하지 않는다.'
        if seed in segment['text']:
            prompt = '기본키의 역할과 NULL 허용 여부를 각각 설명하시오.'
            answers = ['행을 고유하게 식별한다.', 'NULL을 허용하지 않는다.']
            quote = seed
            targets = ['pk-allows-null'] if any(i['issue_id'] == 'pk-allows-null' for i in data['priority_issues']) else []
        else:
            prompt = '강의에서 제시한 핵심 문장을 하나 쓰시오.'
            quote = segment['text'].strip()[:1000]
            answers, targets = [quote], []
        output = {'questions': [dict(id='q01', prompt=prompt, criteria=[dict(id=f'c{i:02}', answer=a, points=1) for i, a in enumerate(answers, 1)], source_refs=[dict(lecture_id=lec['id'], locator=segment['locator'], quote=quote)], target_issue_ids=targets)]}
    elif skill == 'notes':
        lec = data['lectures'][0]
        segment = next(s for s in lec['segments'] if s['text'].strip())
        quote = segment['text'].strip()[:500]
        markdown = (f'## 핵심 개념\n\n- {quote}\n\n> 꼭 기억할 점: {quote}\n\n'
                    '## 비교\n\n| 항목 | 내용 |\n| --- | --- |\n| 근거 | 강의 자료 |\n\n## 주의할 함정\n\n- 근거 없는 내용을 외우지 않는다.')
        output = dict(title='요점 정리', markdown=markdown, source_refs=[dict(lecture_id=lec['id'], locator=segment['locator'], quote=quote)])
    elif skill == 'grader':
        segments = data['submission']['segments']
        items = []
        for q in data['exam']['questions']:
            line = next((s for s in segments if s['text'].strip().startswith(q['id'] + ':')), None)
            if line is None and len(data['exam']['questions']) == 1:
                line = next((s for s in segments if s['text'].strip()), None)
            phrase = line['text'].strip()[:2000] if line else ''
            issues = []
            awards = []
            for c in q['criteria']:
                answer = c['answer'].rstrip('.')
                accepted = answer in phrase or (answer == '행을 고유하게 식별한다' and '행을 고유하게 식별' in phrase)
                awards.append(dict(criterion_id=c['id'], awarded=c['points'] if accepted else 0))
                if answer == 'NULL을 허용하지 않는다' and 'NULL을 허용한다' in phrase:
                    issues.append(dict(kind='misconceptions', issue_id='pk-allows-null', title='기본키는 NULL을 허용한다'))
            items.append(dict(question_id=q['id'], answer_refs=[dict(locator=line['locator'], quote=phrase)] if line else [], awards=awards, issues=issues, comment='계약 테스트용 규칙 채점입니다.'))
        output = dict(items=items, review_reasons=[])
    elif skill == 'interviewer':
        action, state = data['action'], data['state']
        rows = [(l['id'], r) for l in data['lectures'] for r in l['segments']]
        lid, segment = next(((i, r) for i, r in rows if not r['text'].startswith('#')), rows[0])
        quote = segment['text'].strip()[:200]
        ref = dict(lecture_id=lid, locator=segment['locator'], quote=quote)
        goal = quote.split()[0] + ' 핵심 내용 회상'
        question = f"{segment['locator']}에 나온 핵심 내용을 한 문장으로 말해 볼래?"
        if action == 'end':
            summary = dict(independent=[], fixed_with_help=[], still_stuck=[], not_asked=[])
            retain = []
            for t in data['turns']:
                if a := t.get('assessment'):
                    retain.append(t['turn'])
                    key = {'independent': 'independent', 'stuck': 'still_stuck'}.get(a['help_status'], 'fixed_with_help')
                    summary[key].append(a['goal'])
            output = dict(summary=summary, next_question=question, retain=retain)
        else:
            output = dict(goal=goal, evidence=ref, scope=state['scope'] if state else data['message'] or '선택 자료 전체',
                          reply=question)
            if action == 'explain':
                output.update(move='down', goal='핵심 표현 구분', reply=f'{quote} 여기서 중요한 표현은 뭐야?')
            elif action == 'hint':
                output.update(reply=f"첫 단어는 {quote.split()[0]}야. {question}")
            elif action == 'skip':
                output.update(reply='다음 부분에서 기억나는 내용은 뭐야?')
            elif action == 'answer':
                success = data['message'] == quote
                status = 'independent' if success else 'stuck'
                if success and (state['hint_used'] or state['explained']):
                    status = 'after_hint' if state['hint_used'] else 'after_explanation'
                if data['message'] == '모르겠어' or success:
                    output['assessment'] = dict(goal=goal, student=data['message'], understood='원문 회상' if success else '미확인',
                                                remaining='단서 없이 회상', support='회상 확인' if success else '회상에 막힘',
                                                help_status=status, next_question=question, evidence=ref)
                output.update(reply='어느 표현을 근거로 그렇게 생각했어?', move='up' if state['return_to'] else 'stay')
    elif skill == 'tutor':
        evidence = [s['text'].strip()[:500] for a in data['attachments'] for s in a['segments'] if s['text'].strip()]
        output = {'answer': 'Fixture 참고 자료: ' + ' / '.join(evidence[:5]) if evidence else 'Fixture: 선택한 자료가 없습니다.'}
    elif skill == 'memory':
        asked = [t['prompt'] for t in data['conversation'] if t['prompt']]
        areas = (('예시', 'style', '예시를 먼저 보여 주는 설명을 좋아함'), ('이해했', 'known', '기본키의 역할'))
        add = [dict(area=area, text=text, quote=next(q for q in asked if word in q)[:500]) for word, area, text in areas if any(word in q for q in asked)]
        output = dict(title=(asked or ['대화'])[0][:80], asked=[q[:300] for q in asked[:8]], understood=[], stuck=[], next_steps=[], add=add, remove=[],
                      weaknesses=[dict(issue_id='pk-null', title='기본키와 NULL의 관계', signal='said_confused', quotes=[q[:500]]) for q in asked if '헷갈' in q][:1])
    else:
        raise ValueError
    return dict(protocol_version=1, skill=skill, output=output)


if __name__ == '__main__':
    json.dump(run(json.load(sys.stdin)), sys.stdout, ensure_ascii=False)
