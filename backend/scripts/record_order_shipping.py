"""Record verified Brickwith shipping observations from a JSON array on stdin."""
import argparse
import json
import re
import subprocess
import sys

FIELDS = ('order_id', 'supplier_order_id', 'status', 'tracking_url', 'observed_at')


def record_observations(observations, project_ref):
    if not isinstance(observations, list):
        raise ValueError('Expected an array of shipping observations.')
    if not re.fullmatch(r'[a-z]{20}', project_ref):
        raise ValueError('Invalid Supabase project reference.')
    requests = [{key: row[key] for key in FIELDS} for row in observations]
    if not requests:
        return []
    order_ids = [request['order_id'] for request in requests]
    if any(type(order_id) is not int or order_id < 1 for order_id in order_ids) or len(set(order_ids)) != len(order_ids):
        raise ValueError('Expected one observation per valid order number.')

    # Encode the payload so values cannot change the structure of the SQL statement.
    payload = json.dumps(requests).encode().hex()
    query = f"""
      SELECT jsonb_agg(jsonb_build_object('order_id', order_id, 'result',
        public.record_brickwith_shipping(order_id, supplier_order_id, status, tracking_url, observed_at)
      ) ORDER BY order_id) AS results
      FROM jsonb_to_recordset(convert_from(decode('{payload}', 'hex'), 'UTF8')::jsonb)
        AS updates(order_id bigint, supplier_order_id text, status text, tracking_url text, observed_at timestamptz)
    """
    result = subprocess.run(
        ['supabase', 'db', 'query', '--linked', '--project-ref', project_ref, '--output', 'json', query],
        capture_output=True, text=True, timeout=90, check=True,
    )
    return json.loads(result.stdout)['rows'][0]['results']


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--project-ref', required=True, help='Supabase project reference to update.')
    options = parser.parse_args()
    try:
        print(json.dumps(record_observations(json.load(sys.stdin), options.project_ref)))
    except (KeyError, TypeError, ValueError):
        sys.exit('Invalid tracking input or unexpected Supabase response.')
    except (OSError, subprocess.SubprocessError):
        sys.exit('Supabase could not record the observations. Check the project, migration and CLI access.')


if __name__ == '__main__':
    main()
