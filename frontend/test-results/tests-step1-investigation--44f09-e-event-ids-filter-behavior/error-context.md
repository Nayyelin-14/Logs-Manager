# Instructions

- Following Playwright test failed.
- Explain why, be concise, respect Playwright best practices.
- Provide a snippet of code with the fix, if possible.

# Test info

- Name: tests/step1-investigation.spec.ts >> STEP 1: Event ID Filter Investigation >> Investigate event_ids filter behavior
- Location: tests/step1-investigation.spec.ts:26:3

# Error details

```
Test timeout of 30000ms exceeded.
```

```
Error: locator.click: Test timeout of 30000ms exceeded.
Call log:
  - waiting for locator('button[role="row"]').first()

```

# Page snapshot

```yaml
- generic [ref=e2]:
  - generic [ref=e4]:
    - complementary [ref=e5]:
      - generic [ref=e6]:
        - generic [ref=e10]:
          - generic [ref=e11]: LogManager
          - generic [ref=e12]: Security operations
        - generic [ref=e13]: Console secure
      - generic [ref=e15]:
        - paragraph [ref=e16]: Security operations workspace
        - heading "Follow an event through to action." [level=1] [ref=e17]: Follow an eventthrough to action.
        - paragraph [ref=e18]: Inspect incoming activity, maintain detection logic, and keep response work in one tenant-aware console.
        - generic [ref=e19]:
          - generic [ref=e20]:
            - generic [ref=e21]: "01"
            - generic [ref=e22]: Ingest
            - generic [ref=e23]: Normalize incoming events
          - generic [ref=e27]:
            - generic [ref=e28]: "02"
            - generic [ref=e29]: Detect
            - generic [ref=e30]: Evaluate persisted rules
          - generic [ref=e34]:
            - generic [ref=e35]: "03"
            - generic [ref=e36]: Respond
            - generic [ref=e37]: Review and resolve alerts
      - paragraph [ref=e42]: Logs · Alerts · Rules · Access
    - main [ref=e52]:
      - generic [ref=e57]:
        - generic [ref=e58]:
          - paragraph [ref=e59]: Workspace access
          - heading "Sign in to LogManager" [level=1] [ref=e60]
          - paragraph [ref=e61]: Use your workspace credentials to open the security console.
        - generic [ref=e63]:
          - generic [ref=e64]:
            - generic [ref=e65]: Email
            - textbox "you@company.com" [ref=e66]
          - generic [ref=e67]:
            - generic [ref=e68]: Password
            - generic [ref=e70]:
              - textbox [ref=e71]
              - button "Show password" [disabled]
              - generic [ref=e72]: Show password
          - button "Sign in" [ref=e73]
        - paragraph [ref=e76]: New to LogManager? Contact your administrator for access.
      - generic [ref=e77]:
        - paragraph [ref=e78]: © 2026 LogManager
        - paragraph [ref=e79]: Tenant-aware access
  - button "Open Tanstack query devtools" [ref=e130] [cursor=pointer]
  - region "Notifications alt+T"
```

# Test source

```ts
  1  | import { test, expect } from '@playwright/test';
  2  | 
  3  | const BASE_URL = 'http://localhost:5173';
  4  | 
  5  | test.describe('STEP 1: Event ID Filter Investigation', () => {
  6  |   let sessionCookies: string;
  7  |   
  8  |   test('Login as admin and get session cookie', async ({ page, request }) => {
  9  |     // Login
  10 |     await page.goto(`${BASE_URL}/login`);
  11 |     await page.fill('input[name="email"], input[type="email"]', 'admin@demo.local');
  12 |     await page.fill('input[name="password"], input[type="password"]', 'adminpass123');
  13 |     await page.click('button[type="submit"]');
  14 |     await page.waitForTimeout(4000);
  15 |     
  16 |     // Get cookies
  17 |     const cookies = await page.context().cookies();
  18 |     const sessionCookie = cookies.find(c => c.name === 'session');
  19 |     expect(sessionCookie).toBeTruthy();
  20 |     
  21 |     // Store for later use
  22 |     sessionCookies = `session=${sessionCookie!.value}`;
  23 |     console.log('Session cookie obtained');
  24 |   });
  25 |   
  26 |   test('Investigate event_ids filter behavior', async ({ page, request }) => {
  27 |     // Get a valid event ID from alerts
  28 |     await page.goto(`${BASE_URL}/alerts`);
  29 |     await page.waitForTimeout(3000);
  30 |     
  31 |     // Click on first alert
  32 |     const firstAlertRow = page.locator('button[role="row"]').first();
  33 |     
  34 |     // Click the alert row
> 35 |     await firstAlertRow.click();
     |                         ^ Error: locator.click: Test timeout of 30000ms exceeded.
  36 |     await page.waitForTimeout(500);
  37 |     
  38 |     // Get event IDs from the alert detail panel (checking "Linked telemetry" section)
  39 |     const eventIdElements = page.locator('[aria-label="Alert detail workspace"]', { state: 'attached' })
  40 |       .locator('text=/events/')
  41 |       .locator('xpath=../../following-sibling::*[1]//span[@class="font-mono"]');
  42 |     
  43 |     const eventIdCount = await eventIdElements.count();
  44 |     console.log(`Found ${eventIdCount} event IDs in alert`);
  45 |     
  46 |     if (eventIdCount > 0) {
  47 |       const firstEventId = await eventIdElements.first().textContent();
  48 |       console.log(`First event ID: ${firstEventId?.substring(0, 30)}...`);
  49 |       
  50 |       // Click View Related Logs
  51 |       const viewRelatedLogsBtn = page.locator('[aria-label="Alert detail workspace"]').locator('button:has-text("View Related Logs")');
  52 |       if (await viewRelatedLogsBtn.isVisible()) {
  53 |         await viewRelatedLogsBtn.click();
  54 |         await page.waitForTimeout(2000);
  55 |         
  56 |         // Get the URL
  57 |         const url = page.url();
  58 |         console.log(`URL after click: ${url}`);
  59 |         
  60 |         // Now make a direct API call with the URL params
  61 |         const urlObj = new URL(url);
  62 |         const eventName = urlObj.searchParams.get('event_ids');
  63 |         const tenant = urlObj.searchParams.get('tenant');
  64 |         
  65 |         console.log(`event_ids parameter: ${eventName}`);
  66 |         console.log(`tenant parameter: ${tenant}`);
  67 |         
  68 |         // Make API call with session cookie
  69 |         if (sessionCookies) {
  70 |           const apiResponse = await request.get(
  71 |             `http://localhost:8000/api/events?limit=25&tenant=${tenant || 'demoa'}&event_ids=${eventName}`,
  72 |             {
  73 |               headers: { 'Cookie': sessionCookies }
  74 |             }
  75 |           );
  76 |           
  77 |           const apiData = await apiResponse.json();
  78 |           console.log(`API Response status: ${apiResponse.status()}`);
  79 |           console.log(`API Response total: ${apiData.total}`);
  80 |           console.log(`API Response logs count: ${apiData.logs?.length || 0}`);
  81 |           console.log(`API Response event IDs: ${apiData.logs?.map((e: any) => e.id.substring(0, 20)).join(', ') || 'none'}`);
  82 |         }
  83 |       }
  84 |     }
  85 |     
  86 |     // Screenshot current page
  87 |     await page.screenshot({ path: 'test-results/step1-investigation.png', fullPage: true });
  88 |     console.log('Screenshot saved to test-results/step1-investigation.png');
  89 |   });
  90 | });
  91 | 
```