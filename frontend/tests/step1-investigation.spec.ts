import { test, expect } from '@playwright/test';

const BASE_URL = 'http://localhost:5173';

test.describe('STEP 1: Event ID Filter Investigation', () => {
  let sessionCookies: string;
  
  test('Login as admin and get session cookie', async ({ page }) => {
    // Login
    await page.goto(`${BASE_URL}/login`);
    await page.fill('input[name="email"], input[type="email"]', 'admin@demo.local');
    await page.fill('input[name="password"], input[type="password"]', 'adminpass123');
    await page.click('button[type="submit"]');
    await page.waitForTimeout(4000);
    
    // Get cookies
    const cookies = await page.context().cookies();
    const sessionCookie = cookies.find(c => c.name === 'session');
    expect(sessionCookie).toBeTruthy();
    
    // Store for later use
    sessionCookies = `session=${sessionCookie!.value}`;
    console.log('Session cookie obtained');
  });
  
  test('Investigate event_ids filter behavior', async ({ page, request }) => {
    // Get a valid event ID from alerts
    await page.goto(`${BASE_URL}/alerts`);
    await page.waitForTimeout(3000);
    
    // Click on first alert
    const firstAlertRow = page.locator('button[role="row"]').first();
    
    // Click the alert row
    await firstAlertRow.click();
    await page.waitForTimeout(500);
    
    // Get event IDs from the alert detail panel (checking "Linked telemetry" section)
    const eventIdElements = page.locator('[aria-label="Alert detail workspace"]', { state: 'attached' })
      .locator('text=/events/')
      .locator('xpath=../../following-sibling::*[1]//span[@class="font-mono"]');
    
    const eventIdCount = await eventIdElements.count();
    console.log(`Found ${eventIdCount} event IDs in alert`);
    
    if (eventIdCount > 0) {
      const firstEventId = await eventIdElements.first().textContent();
      console.log(`First event ID: ${firstEventId?.substring(0, 30)}...`);
      
      // Click View Related Logs
      const viewRelatedLogsBtn = page.locator('[aria-label="Alert detail workspace"]').locator('button:has-text("View Related Logs")');
      if (await viewRelatedLogsBtn.isVisible()) {
        await viewRelatedLogsBtn.click();
        await page.waitForTimeout(2000);
        
        // Get the URL
        const url = page.url();
        console.log(`URL after click: ${url}`);
        
        // Now make a direct API call with the URL params
        const urlObj = new URL(url);
        const eventName = urlObj.searchParams.get('event_ids');
        const tenant = urlObj.searchParams.get('tenant');
        
        console.log(`event_ids parameter: ${eventName}`);
        console.log(`tenant parameter: ${tenant}`);
        
        // Make API call with session cookie
        if (sessionCookies) {
          const apiResponse = await request.get(
            `http://localhost:8000/api/events?limit=25&tenant=${tenant || 'demoa'}&event_ids=${eventName}`,
            {
              headers: { 'Cookie': sessionCookies }
            }
          );
          
          const apiData: { total: number; logs?: { id: string }[] } = await apiResponse.json();
          console.log(`API Response status: ${apiResponse.status()}`);
          console.log(`API Response total: ${apiData.total}`);
          console.log(`API Response logs count: ${apiData.logs?.length || 0}`);
          console.log(`API Response event IDs: ${apiData.logs?.map((e) => e.id.substring(0, 20)).join(', ') || 'none'}`);
        }
      }
    }
    
    // Screenshot current page
    await page.screenshot({ path: 'test-results/step1-investigation.png', fullPage: true });
    console.log('Screenshot saved to test-results/step1-investigation.png');
  });
});
