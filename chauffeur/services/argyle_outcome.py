"""Pure, conservative classification of a turn's actual effects.

New tools are reads for this purpose until explicitly reviewed here. Preparing
an approval, asking another person, navigation and model prose are not effects.
"""
import json

# Shared with the router's escalation policy; keep sub-action reads in one place.
READ_ACTIONS = {
    'house_watch': ('list',),
    'house': ('find', 'read', 'history', 'locate'),
    'music': ('now',), 'memory': ('list',), 'look': ('show',), 'style': ('show',), 'fun': ('list',),
}

# Reviewed against TOOL_SCHEMAS (including the chat declarations it incorporates).
ACTION_TOOLS = frozenset('''
answer_occasion_question stamp_occasion_template add_occasion_dishes set_occasion_menu
add_occasion_gift_list start_drive update_drive_status add_routing_rule delete_routing_rule
add_priority_rule delete_priority_rule run_solver add_override delete_override update_memory
add_errand update_errand delete_errand set_errand_habits forget_errand_preference
add_errand_rule delete_errand_rule generate_trip_plan add_trip_poi add_trip_accommodation
edit_trip_accommodation edit_trip_poi generate_trip_flights add_trip_flight edit_trip_flight
delete_trip_flight award_pet_xp adjust_points contribute_to_family_goal reopen_chore
send_family_message send_direct_message announce_to_room dismiss_insight board_keep board_buy board_combine
add_project_step add_to_project set_project_state set_step_state start_mission_for start_project
claim_chore post_weekly_digest settle_double_booking decide_optional_event set_event_optional cancel_event restore_event
group_events_ride_together ungroup_event add_kid_task complete_kid_task set_household_status
add_shopping_items check_off_shopping_item remove_shopping_item_by_name add_meal_to_repertoire
add_meal_ingredients_to_list mark_meal_served mark_leftovers clear_leftovers refine_meal_dish
change_tonights_plate add_dishes approve_week_dinners set_meal_rule plan_specific_dinner
unlock_dinner pair_dishes unpair_dishes set_dish_scope set_dish_categories set_hosting
add_occasion add_occasion_guests set_occasion_attendance source_for_occasion set_dish_prep
clear_dish_prep schedule_shopping_trip launch_mission create_thread create_trip create_list
remove_override_for_event_fuzzy assign_driver_to_event_fuzzy clear_trip_itinerary
schedule_trip_itinerary auto_schedule_trip_itinerary answer_request add_household_task
complete_household_task claim_household_task cover_with_assist update_thread_action
add_thread_note close_thread log_program_session set_taught_line start_route complete_route
'''.split())

ACTION_ARGS = {
    'house_watch': ('action', ('watch_for','set_mode','forget','answer')),
    'house': ('action', ('act',)),  # app opens a TV app, rather than completing an ask.
    'music': ('action', ('play', 'pause', 'resume', 'next', 'previous', 'stop', 'volume')),
    'memory': ('action', ('remember', 'forget')),
    'style': ('action', ('set', 'reset')),
    'look': ('action', ('set', 'reset')),
    'fun': ('action', ('add', 'save', 'not_for_us', 'done')),
    'manage_car': ('action', ('create', 'update', 'delete', 'set_unavailable', 'clear_unavailable')),
    'manage_trip_rules': ('action', ('create', 'enable', 'disable', 'delete')),
    'manage_trip_flights': ('action', ('generate', 'add', 'edit', 'delete')),
    'house_design': ('action', ('edit', 'accept', 'reread', 'add_building', 'set_building',
                                'remove_building', 'set_model_low')),
    'answer_ask': ('answer', ('yes',)),
    'act_on_situation': ('verb', ('go_to', 'assign', 'do', 'done', 'skip', 'advance', 'answer',
                                   'close', 'snooze', 'dismiss', 'own', 'subject')),
}


def outcome(reply, executed_results, gave_up):
    if reply.get('status') == 'stopped':
        return None
    if reply.get('status') == 'error' or gave_up:
        return 'couldnt'
    succeeded = failed = unsettled = False
    for signature, result in executed_results.items():
        try:
            name, raw = signature.split(':', 1)
            args = json.loads(raw)
        except (ValueError, TypeError):
            continue
        if not isinstance(args, dict):
            continue
        if name not in ACTION_TOOLS:
            spec = ACTION_ARGS.get(name)
            if not spec or args.get(spec[0]) not in spec[1]:
                continue
        if not isinstance(result, dict):
            unsettled = True
            continue
        status = result.get('status')
        if status is None:
            unsettled = True
            continue
        if result.get('error') or status in ('error', 'refused', 'failed'):
            failed = True
        elif status in ('success', 'ok', 'done', 'completed'):
            if result.get('changed') is not False:
                succeeded = True
        else:
            unsettled = True
    if succeeded:
        return 'done'
    if failed and not unsettled and not reply.get('needs_clarification'):
        return 'couldnt'
    return None
