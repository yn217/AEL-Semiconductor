"""Issue stable row IDs for an isolated pattern draft without changing the source."""
import re


def issue_row_id(pattern, kind, issued):
    if kind not in ('stimulus', 'expected') or not isinstance(issued, list):
        raise ValueError('Invalid row kind or issued IDs')
    if len(issued) > 10000 or any(not isinstance(i, str) or len(i) > 128 for i in issued):
        raise ValueError('Invalid issued IDs')
    used = set(issued) | {row['id'] for key in ('stimulus', 'expected') for row in pattern.get(key, [])}
    prefix = 'ST' if kind == 'stimulus' else 'CP'
    numbers = [int(m.group(1)) for row_id in used
               if (m := re.fullmatch(prefix + r'-(\d{1,12})', row_id))]
    return f'{prefix}-{max(numbers, default=0) + 1:02d}'
