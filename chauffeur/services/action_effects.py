"""What a button says, and what tapping it will do.

Design: docs/design/double-booked.md, section 6. Code writes these words, never
a model, so a label can never promise something else than what runs.

`describe` takes a plain action type and target names. It knows nothing about
schedules, members or storage: pass the words, get the words.

    describe('assign', {'person': 'Dana', 'thing': 'Thursday pickup'})
    -> {'kind': 'assign',
        'label': 'Assign Dana to Thursday pickup',
        'effect': 'Changes the schedule now. Nobody is asked first.'}

Targets, all optional strings:
    person   who it is about, or who is asked
    thing    what it is about: 'Thursday pickup', 'Milk', 'Piano'
    request  what somebody is asked to do: 'take Thursday pickup'

An effect says only what is always true. "Nobody is messaged" would not be: a
changed drive today or tomorrow still sends its driver the usual notice.
"""

# kind -> (label with its targets, label without them, effect)
_WORDS = {
    'assign': ('Assign {person} to {thing}', 'Assign a driver',
               'Changes the schedule now. Nobody is asked first.'),
    'unassign': ('Clear the driver for {thing}', 'Clear the driver',
                 'Changes the schedule now. Drivers are planned again.'),
    # Tapping sends it. Nothing is previewed.
    'ask': ('Ask {person} to {request}', 'Ask them',
            'Sends the question now. Nothing changes until they say yes.'),
    # Tapping opens the choice of app, text, email or in person.
    'ask_pick': ('Ask {person} to {request}', 'Ask someone',
                 'You choose how to ask. Nothing is sent yet.'),
    # Tapping shows the words in a box first.
    'message': ('Message {person}', 'Send a message',
                'You see the words first. Nothing is sent yet.'),
    'plan': ('Make a plan', 'Make a plan', 'Writes steps for you to approve.'),
    'prepare': ('Get this step ready', 'Get this step ready',
                'Argyle works it out and shows you. Nothing changes yet.'),
    'discuss': ('Talk it over with Argyle', 'Talk it over with Argyle',
                'Opens a chat. Nothing changes yet.'),
    'choose': ('Going to {thing}', 'Choose one',
               'Only this person, only this day. Drivers are planned again.'),
    'skip': ('Skip {thing}', 'Skip this one',
             'Only this one. The rest of the series stays.'),
    'create_event': ('Add {thing} to the calendar', 'Add to the calendar',
                     'Adds it to the calendar now.'),
    'add': ('Add {thing}', 'Add it', 'Adds it now.'),
    'change': ('Change {thing}', 'Change it', 'Changes it now.'),
    'remove': ('Remove {thing}', 'Remove it', 'Removes it now.'),
    'record': ('Yes, it happened', 'Yes, it happened', 'Records it now.'),
    'open': ('Open {thing}', 'Open it', 'Opens it for you to change. Nothing changes yet.'),
    # An action nobody has worded. It must not sound safer than it is.
    'run': ('Do it', 'Do it', 'Runs as soon as you tap.'),
}

# These handlers have effects more specific than a generic add or ask.
_WORDS.update({
    'week_plan': ('Approve the meal plan', 'Approve the meal plan',
                  'Pins the current meal plan and adds missing ingredients to the shopping list.'),
    'shopping_trip': ('Plan the shopping trip', 'Plan the shopping trip',
                      'Adds a shopping errand, if the store is known.'),
    'invitation': ('Track {thing}', 'Track this invitation',
                   'Tracks the occasion and marks the invited people attending.'),
    'outside_ask': ('Get words to ask {person}', 'Get words to ask someone',
                    'Writes a text for you to send. Argyle checks back later.'),
    'deal_ask': ('Ask everyone involved', 'Ask everyone involved',
                 'Sends the questions now. Nothing changes until everyone says yes.'),
    'board_round': ('Start the search', 'Start the search',
                    'Starts the approved search now.'),
})

# Named actions -> kind. A name that is a kind already needs no entry.
ACTION_KINDS = {
    'choose_double_booking': 'choose',
    'reassign_driver': 'assign',
    'assist_assignment': 'assign',
    'clear_assignment': 'unassign',
    'add_routing_rule': 'add',
    'delete_routing_rule': 'remove',
    'add_priority_rule': 'add',
    'delete_priority_rule': 'remove',
    'add_errand': 'add',
    'update_errand': 'change',
    'delete_errand': 'remove',
    'add_errand_rule': 'add',
    'add_car_stop': 'add',
    'approve_week_plan': 'week_plan',
    'add_shopping_errand': 'shopping_trip',
    'add_invited_occasion': 'invitation',
    'skip_occurrence': 'skip',
    'ask_deal': 'deal_ask',
    # Hands back words for the person to send; the app sends nothing itself.
    'ask_outside_hand': 'outside_ask',
    'log_program_session': 'record',
    'reshape_program': 'open',
    'change_program_days': 'open',
}


def kind_of(action_type) -> str:
    """The kind of thing this action does. Unknown names are 'run'."""
    name = str(action_type or '').strip()
    return ACTION_KINDS.get(name) or (name if name in _WORDS else 'run')


def describe(action_type, targets=None) -> dict:
    """{'kind', 'label', 'effect'} for a button. Never raises."""
    kind = kind_of(action_type)
    full, bare, effect = _WORDS[kind]
    given = {k: ' '.join(str(v).split()) for k, v in (targets or {}).items() if v}
    try:
        label = full.format(**given)
    except KeyError:
        label = bare
    return {'kind': kind, 'label': label, 'effect': effect}
