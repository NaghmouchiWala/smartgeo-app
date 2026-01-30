# Real Authentication & Project Management Implementation

This guide documents the real authentication and project management flow that has been implemented.

## Files Created

### 1. `/lib/auth.ts`
**Purpose**: Client-side authentication helper managing JWT tokens, user data, and project IDs.

**Key Functions**:
- `getToken() / setToken() / clearToken()` - JWT token management
- `getUser() / setUser() / clearUser()` - User data management
- `getProjectId() / setProjectId() / clearProjectId()` - Project ID management
- `logout()` - Clear all auth data
- `isAuthenticated()` - Check if user has valid token
- `hasProject()` - Check if project ID is set

**Usage**:
```typescript
import { getToken, setToken, getUser, setUser, getProjectId, setProjectId } from '@/lib/auth'

// After login
setToken(accessToken)
setUser(userData)

// Before API calls
const token = getToken()
const projectId = getProjectId()
```

### 2. `/app/signup/page.tsx` (Updated)
**Purpose**: User registration page with real backend integration.

**Features**:
- Form validation (name, email, password match)
- Calls `POST /auth/signup` with name, email, password
- Stores token and user on success
- Redirects to `/onboarding`
- Redirects to `/dashboard` if already authenticated

**Flow**: Signup → Backend creates user → Token stored → Onboarding

### 3. `/app/login/page.tsx` (Updated)
**Purpose**: User login page with real backend integration.

**Features**:
- Email and password inputs
- Calls `POST /auth/login` with email, password
- Stores token and user on success
- Redirects to `/onboarding` (to create/select project)
- Auto-redirects if already authenticated with project

**Flow**: Login → Backend validates → Token stored → Onboarding

### 4. `/app/onboarding/page.tsx` (New)
**Purpose**: Website/project creation page.

**Features**:
- Form fields: Website Name, Website URL
- URL validation and normalization (adds https:// if needed)
- Calls `POST /projects` with name, base_url
- Stores returned project_id in localStorage as `seo_project_id`
- Shows current user info and sign-out option
- Redirects to `/dashboard` on success

**Flow**: Onboarding → Create project → Project ID stored → Dashboard

## Files Updated

### 1. `/lib/api-client.ts`
**Changes**:
- Added import of `getToken()` from auth helper
- Automatically includes `Authorization: Bearer <token>` header if token exists
- All API calls now support protected endpoints

**Code**:
```typescript
const token = getToken()
if (token) {
  headers['Authorization'] = `Bearer ${token}`
}
```

### 2. Dashboard Components
**Updated Components**:
- `/components/dashboard-overview-tab.tsx`
- `/components/dashboard-actions-tab.tsx`
- `/components/dashboard-audit-tab.tsx`
- `/components/dashboard-insights-tab.tsx`

**Changes**:
- Each component now accepts `projectId?: string` prop
- All API calls include `project_id` query parameter if projectId exists
- useEffect dependencies updated to re-fetch when projectId changes

**Example**:
```typescript
export function DashboardOverviewTab({ projectId, onActionClick }) {
  useEffect(() => {
    const params = { status: "PROPOSED", limit: 100 }
    if (projectId) params.project_id = projectId
    
    const res = await fetchJSON("/actions/prioritized", params)
    // ...
  }, [projectId])
}
```

### 3. `/app/dashboard/page.tsx`
**Changes**:
- Auth guard: Redirects to `/login` if not authenticated
- Project guard: Redirects to `/onboarding` if no project selected
- Gets user and projectId from localStorage on mount
- Passes projectId to all tab components
- Added `handleChangeWebsite()` to navigate to `/onboarding`
- Shows user info from auth context instead of demo data

**Auth Flow**:
```typescript
useEffect(() => {
  if (!isAuthenticated()) {
    router.push("/login")
    return
  }
  
  const projectId = getProjectId()
  if (!projectId) {
    router.push("/onboarding")
    return
  }
  
  setUser(getUser())
  setProjectId(projectId)
}, [router])
```

## Backend API Expectations

The implementation expects these backend endpoints:

### Authentication
```
POST /auth/signup
body: { name: string, email: string, password: string }
response: { access_token: string, user: { id, name, email } }

POST /auth/login
body: { email: string, password: string }
response: { access_token: string, user: { id, name, email } }
```

### Projects
```
POST /projects
headers: { Authorization: Bearer <token> }
body: { name: string, base_url: string }
response: { id: string, name: string, base_url: string }
```

### Data Endpoints (all require Authorization header)
```
GET /actions/prioritized?project_id=...&status=...&limit=...
GET /pages?project_id=...
```

## Local Storage Schema

```javascript
// JWT Token
localStorage.getItem('seo_token') // "eyJhbGc..."

// User object
localStorage.getItem('seo_user') // '{"id":"...", "name":"...", "email":"..."}'

// Current project ID
localStorage.getItem('seo_project_id') // "project-uuid-here"
```

## User Flow

1. **Landing Page** → Sign In / Start Free Trial (both → `/login`)
2. **Login** → Email + Password → `/onboarding` (if project exists, → `/dashboard`)
3. **Signup** → Create account → `/onboarding`
4. **Onboarding** → Add website → Creates project → `/dashboard`
5. **Dashboard** → Full access to analytics with project-scoped data
6. **Logout** → Clears all data → `/login`
7. **Change Website** (Settings/future) → `/onboarding` to select/create new project

## Environment Variables

```
NEXT_PUBLIC_API_BASE_URL=http://127.0.0.1:8000  (fallback, can be set in .env.local)
```

## Security Notes

- Tokens are stored in localStorage (not HttpOnly - suitable for SPAs, consider upgrading to secure cookies in production)
- All API calls automatically include Authorization header
- Project ID acts as tenant/workspace separator
- Dashboard enforces auth + project selection before showing data

## Testing Locally

1. Ensure backend is running at `http://127.0.0.1:8000`
2. Visit `/signup` to create account
3. Login with created credentials
4. Add a website on `/onboarding`
5. Dashboard shows data scoped to that project
6. Click "Change website" (to be added to Settings/topbar) to create another project

## Future Enhancements

- [ ] Add "Change website" button to dashboard topbar
- [ ] Multi-project switcher
- [ ] Settings page with account management
- [ ] Logout button in dashboard header
- [ ] Password reset flow
- [ ] Email verification
- [ ] OAuth integration
- [ ] API key management
