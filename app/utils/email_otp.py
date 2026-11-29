import logging
import resend
from pathlib import Path
from app.core.config import settings
logger = logging.getLogger(__name__)

# Email template paths
TEMPLATE_DIR = Path(__file__).parent.parent / "templates"
OTP_TEMPLATE_HTML_PATH = TEMPLATE_DIR / "otp_email.html"
OTP_TEMPLATE_TEXT_PATH = TEMPLATE_DIR / "otp_email.txt"


def render_otp_email_html(otp_code: str) -> str:
    """Render OTP email HTML template."""
    try:
        with open(OTP_TEMPLATE_HTML_PATH, 'r', encoding='utf-8') as f:
            html = f.read()
        
        # Replace template variables
        html = html.replace('{{APP_NAME}}', settings.APP_NAME)
        html = html.replace('{{APP_URL}}', settings.APP_URL)
        html = html.replace('{{OTP_CODE}}', otp_code)
        
        return html
    except Exception as e:
        logger.error(f"Error rendering HTML email template: {e}")
        # Fallback to simple HTML
        return f"""
        <html>
            <body style="font-family: Arial, sans-serif; padding: 40px; background-color: #f4f4f5;">
                <div style="max-width: 600px; margin: 0 auto; background: white; padding: 40px; border-radius: 12px;">
                    <h1 style="color: #111827;">Your Login Code</h1>
                    <p style="font-size: 16px; color: #374151;">Enter this code to sign in:</p>
                    <div style="text-align: center; margin: 30px 0;">
                        <span style="font-size: 36px; font-weight: bold; letter-spacing: 8px; color: #667eea;">{otp_code}</span>
                    </div>
                    <p style="font-size: 14px; color: #6b7280;">This code expires in 10 minutes.</p>
                </div>
            </body>
        </html>
        """


def render_otp_email_text(otp_code: str) -> str:
    """Render OTP email plain text template."""
    try:
        with open(OTP_TEMPLATE_TEXT_PATH, 'r', encoding='utf-8') as f:
            text = f.read()
        
        # Replace template variables
        text = text.replace('{{APP_NAME}}', settings.APP_NAME)
        text = text.replace('{{APP_URL}}', settings.APP_URL)
        text = text.replace('{{OTP_CODE}}', otp_code)
        
        return text
    except Exception as e:
        logger.error(f"Error rendering text email template: {e}")
        # Fallback to simple text
        return f"""
{settings.APP_NAME} - Your Login Code

Your one-time login code is:

    {otp_code}

This code expires in 10 minutes.

© 2024 {settings.APP_NAME}
{settings.APP_URL}
        """


async def send_otp_email(email: str, otp_code: str) -> None:
    """
    Send OTP code to user's email using Resend.
    Falls back to console logging if Resend is not configured.
    """
    # Development mode: Log to console
    if not settings.RESEND_API_KEY:
        logger.warning("⚠️  RESEND_API_KEY not configured - OTP will only be logged to console")
        logger.info(f"📧 OTP for {email}: {otp_code}")
        logger.info(f"🔐 OTP Code: {otp_code} (valid for 10 minutes)")
        
        print(f"\n{'='*60}")
        print(f"📧 DEV MODE: OTP Email")
        print(f"{'='*60}")
        print(f"To: {email}")
        print(f"OTP Code: {otp_code}")
        print(f"Valid for: 10 minutes")
        print(f"{'='*60}\n")
        return
    
    # Production mode: Send via Resend
    try:
        
        
        # Configure Resend
        resend.api_key = settings.RESEND_API_KEY
        
        # Render HTML and text versions
        html_content = render_otp_email_html(otp_code)
        text_content = render_otp_email_text(otp_code)
        
        # Send email (with both HTML and plain text)
        params = {
            "from": settings.EMAIL_FROM,
            "to": [email],
            "subject": f"Your {settings.APP_NAME} Login Code: {otp_code}",
            "html": html_content,
            "text": text_content,  # Fallback for email clients that don't support HTML
        }
        
        response = resend.Emails.send(params)
        
        logger.info(f"✅ OTP email sent successfully to {email} (ID: {response.get('id')})")
        
    except ImportError:
        logger.error("❌ Resend library not installed. Run: pip install resend")
        raise Exception("Email service not configured")
    
    except Exception as e:
        logger.error(f"❌ Failed to send OTP email to {email}: {e}")
        raise Exception(f"Failed to send email: {str(e)}")
