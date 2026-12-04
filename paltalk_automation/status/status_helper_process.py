"""Run one status change outside the application's UI process."""
import json
import sys

from .automation import set_presence, set_status


def main():
    try:
        request = json.load(sys.stdin)
        if type(request.get('presence')) is not bool or not isinstance(request.get('message'), str):
            raise ValueError('Invalid status request.')
        if request['presence']:
            set_presence(request['message'])
        else:
            set_status(request['message'])
        response = {'ok': True}
    except Exception as exc:
        response = {'ok': False, 'error': str(exc) or type(exc).__name__}
    sys.stdout.write(json.dumps(response, ensure_ascii=True) + '\n')
    sys.stdout.flush()


if __name__ == '__main__':
    main()
