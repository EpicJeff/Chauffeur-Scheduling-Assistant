"""The shared readiness rule for a parent publish or a completed queued bake."""


class PublishError(Exception):
    def __init__(self, status: int, detail: str):
        super().__init__(detail)
        self.status = status
        self.detail = detail


def publish(round_id, key) -> dict:
    from services import twin_bakes, twin_store
    if type(round_id) is not int:
        raise PublishError(status=400, detail='Choose a house round.')
    if key is None:
        raise PublishError(status=409, detail='Bake this house before publishing.')
    try:
        twin_bakes.check_key(key)
    except ValueError as exc:
        raise PublishError(status=400, detail=str(exc))
    with twin_store.LIFECYCLE, twin_store._LOCK:
        if not any(r['id'] == round_id for r in twin_store.rounds()):
            raise PublishError(status=404, detail='House round not found.')
        lighting = twin_store.round_lighting(round_id)
        try:
            manifest = twin_bakes.read_manifest(key)
        except (OSError, ValueError):
            manifest = None
        ready = (isinstance(manifest, dict) and manifest.get('complete') is True
                 and type(manifest.get('round')) is int and lighting is not None
                 and lighting == twin_store.round_lighting(manifest['round']))
        if not ready:
            raise PublishError(status=409, detail='Bake this house before publishing.')
        result = twin_store.publish(round_id, key)
        return {**result, 'draft_matches': twin_store.draft_matches_published()}

