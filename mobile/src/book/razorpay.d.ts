// react-native-razorpay ships no types; this is the one call the app makes.
declare module "react-native-razorpay" {
  const RazorpayCheckout: { open(options: object): Promise<{ razorpay_payment_id: string; razorpay_order_id: string; razorpay_signature: string }> };
  export default RazorpayCheckout;
}
