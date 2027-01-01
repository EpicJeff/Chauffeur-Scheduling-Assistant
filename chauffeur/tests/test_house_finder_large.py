"""The slow finder groups, in their own file so they run beside the quick ones."""
import test_house_finder as quick

def test_round3_prompt_budget():
    with quick.Fake() as f:
        f.answer = dict(places=[], checks=[], narrow=[])
        for i in range(150):
            quick.storage.save_house_place(dict(id='quill-' + str(i), name='Quill Place ' + str(i), outdoor=False, sources=[], signs=[], by_person=False))
        for i in range(1500):
            f.add('binary_sensor.quill_' + str(i), 'off', 'Quill detector ' + str(i), 'motion', area='')
        with quick.patch.object(quick.ha_api, 'read_history', return_value=[]):
            result = quick.finder._run(quick.NOW, background=False)
        quick.check(not result.get('error') and f.prompts, '9: large loose-detector run completes')
        quick.check(max(len(text) for _, text, _ in f.prompts) <= 60000, '9: full prompt budget')


if __name__ == '__main__':
    test_round3_prompt_budget()
    quick.test_large_house()
    quick.test_realistic_house()
    quick.test_round2_mutations()
    print('house finder, large houses and deliberate breaks: PASS')
