class TrustedProxyRemoteAddrMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        forwarded_for = request.META.get("HTTP_X_FORWARDED_FOR", "")
        if forwarded_for:
            request.META["REMOTE_ADDR"] = forwarded_for.split(",", 1)[0].strip()
        return self.get_response(request)
