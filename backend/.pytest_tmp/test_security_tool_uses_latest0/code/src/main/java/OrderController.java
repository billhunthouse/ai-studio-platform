public class OrderController {
    public Object create(Long id) {
        String sql = "select * from orders where id=" + id;
        return service.createOrder(id);
    }
}
