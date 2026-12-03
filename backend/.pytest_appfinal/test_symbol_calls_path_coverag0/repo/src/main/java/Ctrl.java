package d;
public class Ctrl {
    private Service service;
    public Object create(Long id) {
        return service.createOrder(id);
    }
}
