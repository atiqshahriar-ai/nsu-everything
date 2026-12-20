import { useOutletContext } from 'react-router-dom'
import type { Schema } from '../lib/api'

export type WorkspaceContext = {
  profile: Schema['Profile']
  capabilities: Schema['Capabilities']
  termId: string
  setTermId: (id: string) => void
}
export const useWorkspace = () => useOutletContext<WorkspaceContext>()
