import os
try:
    from dotenv import load_dotenv  # type: ignore
except ModuleNotFoundError:  # pragma: no cover - only hit when dependency missing
    def load_dotenv():
        """Minimal .env loader so the app can run without python-dotenv."""
        env_path = os.path.join(os.getcwd(), '.env')
        if not os.path.exists(env_path):
            return
        with open(env_path, 'r', encoding='utf-8') as env_file:
            for raw_line in env_file:
                line = raw_line.strip()
                if not line or line.startswith('#'):
                    continue
                if '=' not in line:
                    continue
                key, value = line.split('=', 1)
                os.environ.setdefault(key.strip(), value.strip())
        print("Warning: python-dotenv not installed. Loaded .env with fallback parser.")

from cryptography.hazmat.primitives import serialization

from src.clients import KalshiHttpClient, Environment
from src.whale_tracker import WhaleTracker
from config import WhaleTrackerConfig

# Load environment variables
load_dotenv()
env = Environment.PROD  # toggle environment here
KEYID = os.getenv('DEMO_KEYID') if env == Environment.DEMO else os.getenv('PROD_KEYID')
KEYFILE = os.getenv('DEMO_KEYFILE') if env == Environment.DEMO else os.getenv('PROD_KEYFILE')

try:
    with open(KEYFILE, "rb") as key_file:
        private_key = serialization.load_pem_private_key(
            key_file.read(),
            password=None  # Provide the password if your key is encrypted
        )
except FileNotFoundError:
    raise FileNotFoundError(f"Private key file not found at {KEYFILE}")
except Exception as e:
    raise Exception(f"Error loading private key: {str(e)}")

# Initialize the HTTP client
client = KalshiHttpClient(
    key_id=KEYID,
    private_key=private_key,
    environment=env
)

# Create configuration using defaults from config.py
# (all thresholds are now configured in config.py)
config = WhaleTrackerConfig()

# Initialize and start the whale tracker
tracker = WhaleTracker(
    http_client=client,
    config=config
)

if __name__ == "__main__":
    print("Starting Kalshi Whale Tracker...")
    print(f"Environment: {env.value}")
    print(f"Suspicious score threshold: {config.suspicious_score_threshold}")
    print("-" * 50)
    
    try:
        tracker.start()
    except KeyboardInterrupt:
        print("\nShutting down...")
        tracker.stop()
