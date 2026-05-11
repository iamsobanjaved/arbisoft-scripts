import os
import requests

# --- CONFIG ---
WORKSTREAM_TOKEN = os.getenv('WORKSTREAM_TOKEN', 'YOUR_WORKSTREAM_TOKEN')
SOPHIA_TOKEN = os.getenv('SOPHIA_TOKEN', 'YOUR_SOPHIA_TOKEN')

# Endpoints
WORKSTREAM_PEOPLE_URL = 'https://erp.arbisoft.com/api/v1/competencies/lead/people/?offset=0&limit=40'
WORKSTREAM_STRUCTURE_URL = 'https://erp.arbisoft.com/api/v2/competencies/structure/?role=1&person_competency_id={person_competency_id}'
SOPHIA_FRAMEWORKS_URL = 'https://api.platformsophia.com/api/v1/competencies/self-review/frameworks/'
SOPHIA_OVERVIEW_URL = 'https://api.platformsophia.com/api/v1/competencies/self-review/progress/overview/?user_competency_framework_id={framework_id}'
SOPHIA_SELF_EVAL_URL = 'https://api.platformsophia.com/api/v1/competencies/self-review/self-evaluations/?approach=comments-only'

# --- HELPERS ---
def get_workstream_self_competency():
    headers = {'Authorization': f'Token {WORKSTREAM_TOKEN}'}
    resp = requests.get(WORKSTREAM_PEOPLE_URL, headers=headers)
    resp.raise_for_status()
    data = resp.json()
    for entry in data['results']:
        if entry['person_name'] == 'Self':
            return entry['id']
    raise Exception('No self competency found')

def get_workstream_comments(person_competency_id):
    headers = {'Authorization': f'Token {WORKSTREAM_TOKEN}'}
    url = WORKSTREAM_STRUCTURE_URL.format(person_competency_id=person_competency_id)
    resp = requests.get(url, headers=headers)
    resp.raise_for_status()
    data = resp.json()
    # Extract all selected choices with comments
    comments = {}
    for choice in data['active_structure']['choices']:
        for sel in choice.get('selected', []):
            if sel['name'] == 'Self' and sel.get('comments'):
                comments[choice['criteria']] = sel['comments']
    # Also return criteria_id to name mapping
    criteria_id_to_name = {c['id']: c['name'] for c in data['active_structure']['criteria']}
    return comments, criteria_id_to_name

def get_sophia_framework():
    headers = {'Authorization': f'Bearer {SOPHIA_TOKEN}'}
    resp = requests.get(SOPHIA_FRAMEWORKS_URL, headers=headers)
    resp.raise_for_status()
    data = resp.json()
    # Pick the primary framework (or first)
    framework = next((f for f in data if f.get('is_primary')), data[0])
    return framework['id']

def get_sophia_overview(framework_id):
    headers = {'Authorization': f'Bearer {SOPHIA_TOKEN}'}
    url = SOPHIA_OVERVIEW_URL.format(framework_id=framework_id)
    resp = requests.get(url, headers=headers)
    resp.raise_for_status()
    return resp.json()

def map_criteria_to_sophia_subcategories(workstream_comments, sophia_overview):
    # workstream_comments: dict of {criteria_id: comment}
    # criteria_id_to_name: dict of {criteria_id: name}
    # Build a lookup of Sophia subcategories by title
    responses = []
    def build_subcat_lookup():
        lookup = {}
        for parent in sophia_overview['draft_evaluation']['parent_category_scores']:
            for sub in parent['subcategories']:
                lookup[sub['title'].strip().lower()] = sub['id']
        return lookup
    subcat_lookup = build_subcat_lookup()
    return responses  # Placeholder, see main for new logic

def post_to_sophia(framework_id, responses):
    headers = {
        'Authorization': f'Bearer {SOPHIA_TOKEN}',
        'Content-Type': 'application/json'
    }
    payload = {
        'evaluation_comments': '',
        'responses': responses,
        'user_competency_framework_id': framework_id
    }
    resp = requests.post(SOPHIA_SELF_EVAL_URL, headers=headers, json=payload)
    resp.raise_for_status()
    return resp.json()

def main():
    print('Fetching self competency from Workstream...')
    person_competency_id = get_workstream_self_competency()
    print(f'Found self competency id: {person_competency_id}')
    print('Fetching comments from Workstream...')
    workstream_comments, criteria_id_to_name = get_workstream_comments(person_competency_id)
    print(f'Found {len(workstream_comments)} comments.')
    print('Fetching Sophia framework...')
    framework_id = get_sophia_framework()
    print(f'Using Sophia framework id: {framework_id}')
    print('Fetching Sophia overview...')
    sophia_overview = get_sophia_overview(framework_id)
    # Build Sophia subcategory lookup
    subcat_lookup = {}
    for parent in sophia_overview['draft_evaluation']['parent_category_scores']:
        for sub in parent['subcategories']:
            subcat_lookup[sub['title'].strip().lower()] = sub['id']
    # Prepare responses
    responses = []
    for criteria_id, comment in workstream_comments.items():
        title = criteria_id_to_name.get(criteria_id)
        if not title:
            continue
        subcat_id = subcat_lookup.get(title.strip().lower())
        if subcat_id:
            responses.append({
                'category_id': subcat_id,
                'assessment_comments': comment
            })
    print(f'Prepared {len(responses)} responses for Sophia.')
    if not responses:
        print('No responses to submit.')
        return
    print('Posting to Sophia...')
    result = post_to_sophia(framework_id, responses)
    print('Migration complete!')

if __name__ == '__main__':
    main()
