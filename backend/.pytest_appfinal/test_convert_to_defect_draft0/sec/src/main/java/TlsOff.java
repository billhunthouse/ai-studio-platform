public class TlsOff {
    public void init() { builder.setHostnameVerifier(new NoopHostnameVerifier()); }
}
