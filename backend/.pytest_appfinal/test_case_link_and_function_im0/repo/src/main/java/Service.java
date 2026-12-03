package d;
public class Service {
    private Repo repo;
    public Object createOrder(Long id) {
        lock(id);
        return repo.insert(id);
    }
    private void lock(Long id) { }
}
