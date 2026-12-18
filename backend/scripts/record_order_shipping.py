"""Record verified Brickwith shipping observations from a JSON array on stdin."""
import argparse
import json
import sys

from dotenv import dotenv_values
from supabase import create_client

RPC_ARGUMENTS = ('order_id', 'supplier_order_id', 'status', 'tracking_url', 'observed_at')
RESULTS = {'updated', 'unchanged', 'stale', 'supplier_mismatch', 'tracking_conflict', 'order_not_found'}


def record_observations(client, observations):
    # Validate the full input before any writes. PostgreSQL validates individual values.
    if not isinstance(observations, list):
        raise ValueError('Expected an array of shipping observations.')
    requests = [{f'p_{key}': row[key] for key in RPC_ARGUMENTS} for row in observations]

    for args in requests:
        order_id = args['p_order_id']
        if not isinstance(order_id, int) or isinstance(order_id, bool) or order_id < 1:
            raise ValueError('Expected a BrickBuilder order number.')
    results = []
    for args in requests:
        try:
            status = client.rpc('record_brickwith_shipping', args).execute().data
            outcome = status if isinstance(status, str) and status in RESULTS else 'database_error'
        except Exception:
            # Do not emit response bodies containing order data or request headers.
            outcome = 'database_error'
        results.append({'order_id': args['p_order_id'], 'result': outcome})
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--env-file', required=True)
    parser.add_argument('--project-url', required=True, help='Expected Supabase URL for the target environment.')
    options = parser.parse_args()
    config = dotenv_values(options.env_file, interpolate=False)
    url = (config.get('SUPABASE_URL') or '').rstrip('/')
    key = config.get('SUPABASE_SERVICE_ROLE_KEY')
    if not key or url != options.project_url.rstrip('/') or not url.startswith('https://'):
        sys.exit('Supabase credentials are missing or the project URL does not match.')
    try:
        results = record_observations(create_client(url, key), json.load(sys.stdin))
    except (ValueError, KeyError, TypeError):
        sys.exit('Invalid shipping observations or Supabase configuration.')
    print(json.dumps(results))
    return 1 if any(row['result'] == 'database_error' for row in results) else 0


if __name__ == '__main__':
    sys.exit(main())
