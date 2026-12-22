// Frappe UI ships its entire source tree as the root type entry.
// Export exact source contracts used by CampusAI so vue-tsc checks real props/emits.
export { Button } from './node_modules/frappe-ui/src/components/Button'
export { Badge } from './node_modules/frappe-ui/src/components/Badge'
export { TextInput } from './node_modules/frappe-ui/src/components/TextInput'
export { Password } from './node_modules/frappe-ui/src/components/Password'
export { Progress } from './node_modules/frappe-ui/src/components/Progress'
export { Tabs, TabList, TabTrigger, TabPanel } from './node_modules/frappe-ui/src/components/Tabs'
export { Select } from './node_modules/frappe-ui/src/components/Select'
export { Tooltip } from './node_modules/frappe-ui/src/components/Tooltip'
export { Dialog } from './node_modules/frappe-ui/src/components/Dialog'
export { Alert } from './node_modules/frappe-ui/src/components/Alert'
import type { FunctionalComponent } from 'vue'
import type { DropdownProps, DropdownEmits, DropdownSlots } from './node_modules/frappe-ui/src/components/Dropdown/types'
export const Dropdown: FunctionalComponent<DropdownProps, DropdownEmits, DropdownSlots>
export { useColorScheme } from './node_modules/frappe-ui/src/composables/useColorScheme'
