import createClient from 'openapi-fetch'
import type { components, paths } from './schema'

export type Schema = components['schemas']
export const api = createClient<paths>({ baseUrl: import.meta.env.VITE_API_ORIGIN || '' })
let bearer: string | null = null

export function setBearer(token: string | null) {
  bearer = token
}

api.use({
  onRequest({ request }) {
    if (bearer) request.headers.set('Authorization', 'Bearer ' + bearer)
    return request
  },
})

const explanations: Record<string, string> = {
  ai_consent_required: 'Allow AI processing in Settings to use this feature.',
  ai_unavailable: 'AI is unavailable. You can continue with manual tools.',
  ai_daily_limit: 'The daily AI limit was reached. Try again tomorrow.',
  provider_oauth_unconfigured: 'This provider needs approved authorization in the deployment settings.',
  provider_expired: 'Provider authorization has expired. Reconnect to continue.',
  provider_blocked: 'This provider denied access. Check its permissions before reconnecting.',
  provider_rate_limit: 'The provider is rate limiting requests. The worker will retry.',
  provider_unavailable: 'The provider could not be reached. Previously synced data is retained.',
  rds3_mock_unavailable:
    'The fictional RDS3 service is unavailable. Previously synced data is retained.',
  provider_account_mismatch:
    'This grant belongs to a different account. Reconnect the original account or remove the stored source data first.',
  invalid_oauth_state:
    'The connection request expired or was replaced. Start again from Connected Accounts.',
  sync_connection_unavailable: 'Reconnect the account before syncing.',
  potential_duplicate_event: 'A similar event exists. Review it or explicitly keep both.',
  event_requires_clarification: 'Resolve the event’s uncertainty before adding it.',
  policy_invalid: 'Resolve the policy validation issues before confirming.',
  active_plan_exists: 'An active plan already exists. Choose whether to replace it.',
  invalid_simulation_score: 'Choose a pending component and enter a score within its maximum.',
  attendance_future_session_limit:
    'The proposed sessions exceed the remaining sessions in the confirmed policy.',
  verified_attendance_policy_required:
    'Confirm an equal-weight attendance policy before simulating attendance.',
  valid_confirmed_policy_required: 'Confirm a valid course policy to see estimates.',
  assessment_mapping_incomplete: 'Assign categories and maximum scores to each assessment.',
  history_completeness_unconfirmed: 'Confirm whether all relevant attempts are present.',
  missing_grade_points_or_history: 'Add the missing grade points or academic history.',
  record_not_found: 'This record is unavailable.',
}

export class ApiError extends Error {
  constructor(
    public code: string,
    public status: number,
    message?: string,
  ) {
    super(explanations[code] || message || code.replaceAll('_', ' '))
  }
}

export async function take<T>(
  request: Promise<{ data?: T; error?: unknown; response: Response }>,
): Promise<T> {
  const result = await request
  if (!result.response.ok) {
    const error = result.error as { code?: string; message?: string } | undefined
    const retry = result.response.headers.get('Retry-After')
    const problem = new ApiError(error?.code || 'request_failed', result.response.status, error?.message)
    if (retry) problem.message += ' Retry after ' + retry + ' seconds.'
    throw problem
  }
  return result.data as T
}

export function explain(code: string) {
  return explanations[code] || code.replaceAll('_', ' ')
}
